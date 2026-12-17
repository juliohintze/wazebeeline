package android.content;

public class Intent {
    public String action, hex;
    public int delay;
    public String getAction() { return action; }
    public String getStringExtra(String key) { return "hex".equals(key) ? hex : null; }
    public int getIntExtra(String key, int fallback) { return "delay_ms".equals(key) ? delay : fallback; }
}
