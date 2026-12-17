package android.graphics;

public class Canvas {
    public final java.util.List<Integer> colors = new java.util.ArrayList<>();
    public int save() { return 1; }
    public void restore() {}
    public void translate(float x, float y) {}
    public void scale(float x, float y) {}
    public void drawCircle(float x, float y, float r, Paint p) { colors.add(p.color); }
    public void drawPath(Path path, Paint p) { colors.add(p.color); }
}
