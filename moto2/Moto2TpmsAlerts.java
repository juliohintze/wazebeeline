import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationAttributes;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.os.VibratorManager;
import java.util.LinkedHashMap;

/** Presents confirmed pressure alerts and keeps emergencies active until acknowledged. */
final class Moto2TpmsAlerts {
    private static final String CHANNEL = "moto2_tpms_pressure";
    private static final String EMERGENCY_CHANNEL = "moto2_tpms_emergency";
    private static final int ALERT_ID = 0x5450;
    private static final long MOTO_FLASH_HALF_PERIOD_MS = 275;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final Moto2Pressure.Emergencies EMERGENCIES = new Moto2Pressure.Emergencies();
    private static final Runnable REPEAT_MOTO_ALERT = Moto2TpmsAlerts::repeatMotoAlert;
    private static Activity foreground;
    private static AlertDialog popup;
    private static boolean showingEmergency;
    private static final LinkedHashMap<String, String> BATTERY_WARNINGS = new LinkedHashMap<>();
    private static Vibrator vibrator;
    private static boolean motoLedOn;

    static void register(Application app) {
        app.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks() {
            @Override public void onActivityResumed(Activity activity) {
                activityResumed(activity);
            }

            @Override public void onActivityPaused(Activity activity) {
                if (foreground == activity) {
                    foreground = null;
                    // Keep the scan across transitions between Waze activities.
                    MAIN.post(Moto2Waze::refreshTpmsMonitoring);
                }
            }

            @Override public void onActivityDestroyed(Activity activity) {
                if (popup != null && popup.getOwnerActivity() == activity) {
                    popup.dismiss();
                    popup = null;
                }
            }

            @Override public void onActivityCreated(Activity activity, Bundle state) {}
            @Override public void onActivityStarted(Activity activity) {}
            @Override public void onActivityStopped(Activity activity) {}
            @Override public void onActivitySaveInstanceState(Activity activity, Bundle state) {}
        });
    }

    static boolean emergencyActive() {
        return EMERGENCIES.active();
    }

    static boolean isForeground() {
        return foreground != null;
    }

    static void activityResumed(Activity activity) {
        if (foreground != activity) {
            foreground = activity;
            Moto2Waze.refreshTpmsMonitoring();
            showPopup();
        }
    }

    static void pressureChanged(Context context, String code, Moto2Pressure.PressureRange range, String value) {
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (range != Moto2Pressure.PressureRange.SLIGHTLY_LOW) {
            notifications.cancel(code, ALERT_ID);
        }
        String sensor = Moto2Tpms.name(context, code) + " · " + value;
        String warning = range == Moto2Pressure.PressureRange.VERY_LOW
                ? Moto2Strings.Text.TPMS_ALERT_VERY_LOW.get() : null;
        boolean first = EMERGENCIES.update(code, range, warning == null ? null : warning + "\n" + sensor);
        if (range == Moto2Pressure.PressureRange.SLIGHTLY_LOW) {
            notify(context, CHANNEL, code, Moto2Strings.Text.TPMS_ALERT_SLIGHTLY_LOW.get(), sensor, false);
        }
        if (warning == null) {
            return;
        }
        if (first) {
            startVibration(context);
            repeatMotoAlert();
        }
        notify(context, EMERGENCY_CHANNEL, null, Moto2Strings.Text.TPMS_EMERGENCY.get(),
                EMERGENCIES.message(), true);
        showPopup();
    }

    private static void notify(Context context, String channel, String tag, String title,
                               String message, boolean emergency) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (context.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                != android.content.pm.PackageManager.PERMISSION_GRANTED || !manager.areNotificationsEnabled()) {
            return;
        }
        NotificationChannel settings = new NotificationChannel(channel, title,
                emergency ? NotificationManager.IMPORTANCE_HIGH : NotificationManager.IMPORTANCE_DEFAULT);
        if (emergency) {
            settings.setSound(null, null);
            settings.enableVibration(false);
        }
        manager.createNotificationChannel(settings);
        var notification = new Notification.Builder(context, channel)
                .setSmallIcon(android.R.drawable.stat_sys_warning)
                .setContentTitle(title)
                .setContentText(message.replace('\n', ' '))
                .setStyle(new Notification.BigTextStyle().bigText(message))
                .setOngoing(emergency)
                .setAutoCancel(!emergency);
        var launch = context.getPackageManager().getLaunchIntentForPackage(context.getPackageName());
        if (launch != null) {
            notification.setContentIntent(PendingIntent.getActivity(context, ALERT_ID, launch,
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        }
        try {
            manager.notify(tag, ALERT_ID, notification.build());
        } catch (SecurityException ignored) {
            // Notification permission may change while the app is running.
        }
    }

    static void batteryLow(String code, String message) {
        BATTERY_WARNINGS.put(code, message);
        showPopup();
    }

    static void clearBatteryWarnings() {
        BATTERY_WARNINGS.clear();
        if (popup != null && !showingEmergency) popup.dismiss();
    }

    private static void showPopup() {
        boolean emergency = EMERGENCIES.active();
        if ((!emergency && BATTERY_WARNINGS.isEmpty()) || foreground == null
                || foreground.isFinishing() || foreground.isDestroyed()) {
            return;
        }
        String message = emergency ? EMERGENCIES.message() : String.join("\n", BATTERY_WARNINGS.values());
        if (popup != null && popup.isShowing()) {
            if (popup.getOwnerActivity() == foreground && showingEmergency == emergency) {
                popup.setMessage(message);
                return;
            }
            popup.dismiss();
        }
        Context context = foreground;
        AlertDialog dialog = new AlertDialog.Builder(context)
                .setTitle((emergency ? Moto2Strings.Text.TPMS_EMERGENCY : Moto2Strings.Text.TPMS_REPLACE).get())
                .setMessage(message)
                .setCancelable(false)
                .setPositiveButton(android.R.string.ok, (current, button) -> {
                    if (popup != current) return;
                    popup = null;
                    if (emergency) {
                        acknowledge(context);
                        MAIN.post(Moto2TpmsAlerts::showPopup);
                    } else {
                        BATTERY_WARNINGS.clear();
                    }
                })
                .create();
        dialog.setOwnerActivity(foreground);
        dialog.setOnDismissListener(current -> {
            if (popup == dialog) {
                popup = null;
            }
        });
        showingEmergency = emergency;
        popup = dialog;
        dialog.show();
    }

    private static void startVibration(Context context) {
        vibrator = context.getSystemService(VibratorManager.class).getDefaultVibrator();
        vibrator.vibrate(VibrationEffect.createWaveform(new long[]{0, 700, 120}, 0),
                VibrationAttributes.createForUsage(VibrationAttributes.USAGE_ALARM));
    }

    private static void repeatMotoAlert() {
        if (EMERGENCIES.active()) {
            motoLedOn = !motoLedOn;
            Moto2Waze.sendPressureEmergency(motoLedOn);
            MAIN.postDelayed(REPEAT_MOTO_ALERT, MOTO_FLASH_HALF_PERIOD_MS);
        }
    }

    private static void acknowledge(Context context) {
        EMERGENCIES.acknowledge();
        MAIN.removeCallbacks(REPEAT_MOTO_ALERT);
        motoLedOn = false;
        if (vibrator != null) {
            vibrator.cancel();
            vibrator = null;
        }
        Moto2Waze.clearPressureEmergency();
        context.getSystemService(NotificationManager.class).cancel(null, ALERT_ID);
    }

    private Moto2TpmsAlerts() {}
}
