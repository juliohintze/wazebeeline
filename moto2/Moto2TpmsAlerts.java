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
    private static final LinkedHashMap<String, String> EMERGENCIES = new LinkedHashMap<>();
    private static final Runnable REPEAT_MOTO_ALERT = Moto2TpmsAlerts::repeatMotoAlert;
    private static Activity foreground;
    private static AlertDialog popup;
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

    static void pressureChanged(Context context, String code, Moto2Tpms.PressureRange range, String value) {
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (range != Moto2Tpms.PressureRange.SLIGHTLY_LOW) {
            notifications.cancel(code, ALERT_ID);
        }
        String sensor = Moto2Tpms.name(context, code) + " · " + value;
        switch (range) {
            case GOOD -> { }
            case SLIGHTLY_LOW -> notify(context, CHANNEL, code,
                    Moto2Strings.Text.TPMS_ALERT_SLIGHTLY_LOW.get(), sensor, false);
            case VERY_LOW, VERY_HIGH -> {
                String warning = (range == Moto2Tpms.PressureRange.VERY_LOW
                        ? Moto2Strings.Text.TPMS_ALERT_VERY_LOW : Moto2Strings.Text.TPMS_ALERT_VERY_HIGH).get();
                emergency(context, code, warning + "\n" + sensor);
            }
        }
    }

    private static void emergency(Context context, String key, String message) {
        boolean first = EMERGENCIES.isEmpty();
        EMERGENCIES.put(key, message);
        if (first) {
            startVibration(context);
            repeatMotoAlert();
        }
        notify(context, EMERGENCY_CHANNEL, null, Moto2Strings.Text.TPMS_EMERGENCY.get(),
                emergencyMessage(), true);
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

    private static String emergencyMessage() {
        return String.join("\n\n", EMERGENCIES.values());
    }

    private static void showPopup() {
        if (EMERGENCIES.isEmpty() || foreground == null || foreground.isFinishing() || foreground.isDestroyed()) {
            return;
        }
        if (popup != null && popup.isShowing()) {
            if (popup.getOwnerActivity() == foreground) {
                popup.setMessage(emergencyMessage());
                return;
            }
            popup.dismiss();
        }
        Context context = foreground;
        AlertDialog dialog = new AlertDialog.Builder(context)
                .setTitle(Moto2Strings.Text.TPMS_EMERGENCY.get())
                .setMessage(emergencyMessage())
                .setCancelable(false)
                .setPositiveButton(android.R.string.ok, (current, button) -> acknowledge(context))
                .create();
        dialog.setOwnerActivity(foreground);
        dialog.setOnDismissListener(current -> {
            if (popup == dialog) {
                popup = null;
            }
        });
        popup = dialog;
        dialog.show();
    }

    private static void startVibration(Context context) {
        vibrator = context.getSystemService(VibratorManager.class).getDefaultVibrator();
        vibrator.vibrate(VibrationEffect.createWaveform(new long[]{0, 700, 120}, 0),
                VibrationAttributes.createForUsage(VibrationAttributes.USAGE_ALARM));
    }

    private static void repeatMotoAlert() {
        if (!EMERGENCIES.isEmpty()) {
            motoLedOn = !motoLedOn;
            Moto2Waze.sendPressureEmergency(motoLedOn);
            MAIN.postDelayed(REPEAT_MOTO_ALERT, MOTO_FLASH_HALF_PERIOD_MS);
        }
    }

    private static void acknowledge(Context context) {
        EMERGENCIES.clear();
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
