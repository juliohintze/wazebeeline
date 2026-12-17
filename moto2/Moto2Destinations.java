import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;

/** Encodes the Moto II saved-place list as SET_DESTINATIONS writes. */
final class Moto2Destinations {
    private static final int FRAGMENT_DATA_BYTES = 18;

    static boolean supportsSync(int major, int minor) {
        return major > 4 || (major == 4 && minor >= 3);
    }

    /** Only switch the selection index when GATT accepts the final fragment. */
    static final class Sync {
        private List<String> sent;
        private List<Moto2StopSearch.Stop> available = List.of();
        private List<Moto2StopSearch.Stop> pending;
        private byte[] lastPacket;

        List<byte[]> update(List<Moto2StopSearch.Stop> places) {
            if (places == null || lastPacket != null) return List.of();
            List<String> names = new ArrayList<>(places.size());
            for (var place : places) names.add(displayName(place.name()));
            if (names.equals(sent)) {
                available = places;
                return List.of();
            }
            sent = names;
            List<byte[]> packets = encode(names);
            pending = places;
            lastPacket = packets.get(packets.size() - 1);
            return packets;
        }

        void accepted(byte[] payload) {
            if (lastPacket != null && payload == lastPacket) {
                available = pending;
                pending = null;
                lastPacket = null;
            }
        }

        List<Moto2StopSearch.Stop> available() {
            return available;
        }
    }

    static String displayName(String name) {
        if (name == null) {
            return Moto2Strings.Text.SAVED_PLACE.get();
        }
        String ascii = Normalizer.normalize(name, Normalizer.Form.NFD)
                .replaceAll("\\p{M}+", "").replaceAll("[^ -~]", " ").trim();
        return ascii.isEmpty() ? Moto2Strings.Text.SAVED_PLACE.get() : ascii;
    }

    static List<byte[]> encode(List<String> names) {
        ByteArrayOutputStream list = new ByteArrayOutputStream();
        for (int index = 0; index < names.size(); index++) {
            byte[] name = names.get(index).getBytes(StandardCharsets.UTF_8);
            ByteArrayOutputStream entry = new ByteArrayOutputStream();
            entry.write(0x08);
            entry.write(1);
            if (index != 0) {
                entry.write(0x10);
                writeVarint(entry, index);
            }
            entry.write(0x1a);
            writeVarint(entry, name.length);
            entry.writeBytes(name);
            list.write(0x0a);
            writeVarint(list, entry.size());
            list.writeBytes(entry.toByteArray());
        }

        byte[] data = list.toByteArray();
        List<byte[]> packets = new ArrayList<>();
        for (int offset = 0; ; offset += FRAGMENT_DATA_BYTES) {
            int length = Math.min(FRAGMENT_DATA_BYTES, data.length - offset);
            boolean last = offset + length == data.length;
            byte[] packet = new byte[length + 2];
            packet[0] = 0x2b;
            packet[1] = (byte) (offset == 0 ? (last ? 0x50 : 0x51) : (last ? 0x53 : 0x52));
            System.arraycopy(data, offset, packet, 2, length);
            packets.add(packet);
            if (last) {
                return packets;
            }
        }
    }

    private static void writeVarint(ByteArrayOutputStream output, int value) {
        while (value >= 128) {
            output.write((value & 0x7f) | 0x80);
            value >>>= 7;
        }
        output.write(value);
    }
}
