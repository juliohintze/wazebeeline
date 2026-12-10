package com.waze.moto2;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.IBinder;
import android.os.Looper;
import java.util.function.Consumer;
import java.util.function.Supplier;

/** Keeps the active Moto II session in the Waze process when its task is removed. */
public final class Moto2ConnectionService extends Service {
    private static final String CHANNEL = "moto2_connection";
    private static final int NOTIFICATION_ID = 0x4d32;
    private static volatile boolean active;
    private static Moto2ConnectionService instance;
    private static Supplier<String> status;
    private static Runnable started;
    private static Runnable stopped;
    private boolean locationEnabled;
    private LocationListener gpsListener;

    public static boolean needsStart(Context context) {
        return !active || (!instance.locationEnabled && hasLocationPermission(context));
    }

    private static boolean hasLocationPermission(Context context) {
        return context.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    public static void updateGps(boolean navigating, Consumer<Location> onLocation) {
        var service = instance;
        if (service == null) {
            return;
        }
        if (!navigating) {
            service.stopGps();
        } else if (service.locationEnabled && service.gpsListener == null) {
            LocationListener listener = onLocation::accept;
            try {
                service.getSystemService(LocationManager.class).requestLocationUpdates(
                        LocationManager.GPS_PROVIDER, 1000, 0, listener, Looper.getMainLooper());
                service.gpsListener = listener;
            } catch (SecurityException | IllegalArgumentException error) {
                android.util.Log.w("Moto2Ble", "Could not subscribe to Moto II GPS", error);
            }
        }
    }

    private void stopGps() {
        if (gpsListener != null) {
            getSystemService(LocationManager.class).removeUpdates(gpsListener);
            gpsListener = null;
        }
    }

    public static void start(Context context, Supplier<String> currentStatus, Runnable onStarted, Runnable onStopped) {
        status = currentStatus;
        started = onStarted;
        stopped = onStopped;
        context.startForegroundService(new Intent(context, Moto2ConnectionService.class));
    }

    public static boolean isActive() {
        return active;
    }

    public static void updateNotification(Context context, String label) {
        if (active) {
            context.getSystemService(NotificationManager.class).notify(NOTIFICATION_ID, notification(context, label));
        }
    }

    private static Notification notification(Context context, String label) {
        return new Notification.Builder(context, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                .setContentTitle("Moto II")
                .setContentText(label)
                .setOngoing(true)
                .build();
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String label = status == null ? null : status.get();
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL, "Moto II", NotificationManager.IMPORTANCE_LOW));
        try {
            int type = ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE;
            if (label != null && hasLocationPermission(this)) {
                try {
                    startForeground(NOTIFICATION_ID, notification(this, label),
                            type | ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION);
                    locationEnabled = true;
                } catch (SecurityException error) {
                    android.util.Log.w("Moto2Ble", "Could not enable Moto II foreground location", error);
                }
            }
            if (!locationEnabled) {
                startForeground(NOTIFICATION_ID, notification(this, label), type);
            }
        } catch (SecurityException error) {
            android.util.Log.w("Moto2Ble", "Lost permission to run Moto II foreground service", error);
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        if (label == null) {
            stopSelf(startId);
        } else {
            instance = this;
            active = true;
            started.run();
        }
        return START_NOT_STICKY;
    }

    @Override public void onDestroy() {
        active = false;
        instance = null;
        stopGps();
        if (stopped != null) {
            stopped.run();
        }
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }
}
