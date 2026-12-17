package android.bluetooth;

public class BluetoothGatt {
    public boolean closed;
    public final java.util.List<byte[]> writes = new java.util.ArrayList<>();
    public void close() { closed = true; }
    public int writeCharacteristic(BluetoothGattCharacteristic c, byte[] value, int type) {
        writes.add(value);
        return 0;
    }
}
