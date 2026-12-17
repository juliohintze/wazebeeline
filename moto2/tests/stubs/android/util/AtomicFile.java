package android.util;

public class AtomicFile {
    private final java.io.File file;
    public AtomicFile(java.io.File file) { this.file = file; }
    public java.io.FileOutputStream startWrite() throws java.io.IOException {
        return new java.io.FileOutputStream(file);
    }
    public void finishWrite(java.io.FileOutputStream out) throws java.io.IOException { out.close(); }
}
