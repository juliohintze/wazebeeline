package com.waze.moto2;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;
import java.util.function.BooleanSupplier;

/** Keeps the active Moto II session in the Waze process when its task is removed. */
public final class Moto2ConnectionService extends Service {
    private static final String CHANNEL = "moto2_connection";
    private static final int NOTIFICATION_ID = 0x4d32;
    private static volatile boolean active;
    private static BooleanSupplier connected;
    private static Runnable stopped;

    public static void start(Context context, String label, BooleanSupplier isConnected, Runnable onStopped) {
        connected = isConnected;
        stopped = onStopped;
        context.startForegroundService(new Intent(context, Moto2ConnectionService.class).putExtra("label", label));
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
        if (connected == null || !connected.getAsBoolean()) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL, "Moto II", NotificationManager.IMPORTANCE_LOW));
        startForeground(NOTIFICATION_ID, notification(this, intent.getStringExtra("label")),
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
        active = true;
        return START_NOT_STICKY;
    }

    @Override public void onDestroy() {
        active = false;
        if (stopped != null) {
            stopped.run();
        }
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }
}
