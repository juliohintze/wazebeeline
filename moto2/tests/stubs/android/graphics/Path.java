package android.graphics;

public class Path {
    public enum FillType { EVEN_ODD }
    public void setFillType(FillType type) {}
    public void close() {}
    public void moveTo(float x, float y) {}
    public void lineTo(float x, float y) {}
    public void rLineTo(float x, float y) {}
    public void quadTo(float a, float b, float c, float d) {}
    public void cubicTo(float a, float b, float c, float d, float e, float f) {}
    public void rCubicTo(float a, float b, float c, float d, float e, float f) {}
}
