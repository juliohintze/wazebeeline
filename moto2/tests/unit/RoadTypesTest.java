import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.zip.DeflaterOutputStream;
import org.junit.Test;
import static org.junit.Assert.*;

public class RoadTypesTest {
    private byte[] tile(boolean badOffset) throws IOException {
        var data = ByteBuffer.allocate(8 + 45 * 4 + 40).order(ByteOrder.LITTLE_ENDIAN);
        data.putInt(45).putInt(2);
        for (int i = 0; i < 45; i++) {
            data.putInt(i <= 8 ? 0 : i <= 29 ? 32 : i <= 43 ? 36 : badOffset ? 41 : 40);
        }
        data.put(new byte[32]);
        data.put(new byte[]{1, 15, 16, 4});
        data.put(new byte[]{16, 0, 21, 15});
        var compressed = new ByteArrayOutputStream();
        try (var stream = new DeflaterOutputStream(compressed)) {
            stream.write(data.array());
        }
        return ByteBuffer.allocate(20 + compressed.size()).order(ByteOrder.LITTLE_ENDIAN)
                .putInt(0x46445a57).putInt(1).putInt(0x30000).putInt(compressed.size())
                .putInt(data.capacity()).put(compressed.toByteArray()).array();
    }

    @Test public void MAP06_extendedAndBaseRoadTypes() throws IOException {
        assertArrayEquals(new byte[]{16,15,16,15}, Moto2RoadTypes.decode(tile(false)));
    }

    @Test public void MAP06_invalidOffsetsAndUnknownFormatAreRejected() throws IOException {
        assertNull(Moto2RoadTypes.decode(null));
        assertNull(Moto2RoadTypes.decode(tile(true)));
        var data = tile(false);
        data[8] = 1;
        assertNull(Moto2RoadTypes.decode(data));
    }
}
