package android.content;

public class Context {
    public final android.os.BatteryManager battery = new android.os.BatteryManager();
    public SharedPreferences prefs;
    public int checkSelfPermission(String permission) { return -1; }
    public Context getApplicationContext() { return this; }
    public <T> T getSystemService(Class<T> type) { return type.cast(battery); }
    public SharedPreferences getSharedPreferences(String name, int mode) {
        if (!"moto2_settings".equals(name) || mode != 0) throw new AssertionError(name);
        return prefs;
    }
}
