package android.graphics.drawable;

public abstract class Drawable {
    public android.graphics.Rect getBounds() { return new android.graphics.Rect(); }
    public abstract void draw(android.graphics.Canvas canvas);
}
