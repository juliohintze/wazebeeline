package android.content;

public abstract class BroadcastReceiver {
    public int code;
    public String message;
    public abstract void onReceive(Context c, Intent i);
    public void setResult(int code, String message, android.os.Bundle extras) {
        this.code = code;
        this.message = message;
    }
}
