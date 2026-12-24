package cn.campus.activity;

import android.Manifest;
import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;

final class RecordingNotice {
    static final int REQUEST_PERMISSION = 23;
    private static final String CHANNEL = "recording";
    private static final int ID = 2300;

    static boolean permitted(Context context) {
        return Build.VERSION.SDK_INT < 33 ||
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
    }

    static void requestIfNeeded(Activity activity, Store store) {
        if (!permitted(activity) && !store.prefs.getBoolean("askedNotice", false)) {
            store.prefs.edit().putBoolean("askedNotice", true).apply();
            activity.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQUEST_PERMISSION);
        }
    }

    static void show(Context context) {
        if (!permitted(context)) return;
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "记录状态", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(context, 0, new Intent(context, ClientActivity.class)
                        .setAction(ClientActivity.SHOW_SETTINGS)
                        .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        manager.notify(ID, new Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_status)
                .setContentTitle(context.getString(R.string.recording_title)).setContentText("打开查看同步状态或暂停记录")
                .setContentIntent(open).setOnlyAlertOnce(true).setOngoing(true).build());
    }

    static void hide(Context context) {
        context.getSystemService(NotificationManager.class).cancel(ID);
    }
}
