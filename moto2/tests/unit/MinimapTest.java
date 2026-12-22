import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.Test;
import static org.junit.Assert.*;

/** Independent decoder of the geometry actually sent over BLE. Coordinates in SVG are screen units. */
public class MinimapTest {
    private static final Path ROOT = Path.of(System.getProperty("moto2.root"));
    private final StringBuilder svg = new StringBuilder();
    private double sin, cos, scale, shift, perspective, depth;
    private int furthestNorthRemaining = Integer.MIN_VALUE;

    @Test public void MAP02_parallelReturnUsesRemainingDistanceWithinGpsMargin() {
        // Northbound on the GPS fix, then southbound on a parallel street about 6 m east.
        assertTrue(northernExtent(54, 340) > 100);
        assertEquals(0, northernExtent(54, 111));
        assertTrue(northernExtent(54, -1) > 100);
        assertTrue(northernExtent(54, 900) > 100);
        // A much more distant return leg must not win even with a matching distance.
        assertTrue(northernExtent(200, 111) > 100);
    }

    private static int northernExtent(int east, int remaining) {
        int[] route = {-1000,0, 1000,0, 1000,east, -1000,east};
        return northernExtent(route, remaining);
    }

    @Test public void MAP02_sameCrossingOnTwoDifferentLegs() {
        int[] route = {-1000,0, 1000,0, 1000,-1000, 0,-1000, 0,1000};
        assertTrue(northernExtent(route, 557) > 100);
        assertEquals(0, northernExtent(route, 111));
    }

    private static int northernExtent(int[] route, int remaining) {
        var decoder = new MinimapTest();
        decoder.render(Moto2Route.frame(route, new Moto2Route.Markers(), 0, 0, 0, false,
                List.of(), null, remaining, null, List.of(), List.of(), null));
        return decoder.furthestNorthRemaining;
    }

    @Test public void MAP01_stopped() throws IOException { check("stopped", 0, 0, 0); }
    @Test public void MAP01_MAP03_MAP05_slow() throws IOException { check("slow", 0, 194, 0); }
    @Test public void MAP01_MAP02_mediumOffRoute() throws IOException { check("off-route", 35, 750, .00035); }
    @Test public void MAP01_fastTurn() throws IOException { check("fast", 90, 1861, 0); }

    @Test public void MAP01_noEarlyProfileSwitch() {
        for (int boundary : new int[]{194, 750, 1861}) {
            var before = new Moto2Route.MapViewport(0, boundary - 1);
            var after = new Moto2Route.MapViewport(0, boundary);
            // At north=0 the four profiles extend about 300, 237, 260 and 303 m east.
            int east = switch (boundary) {
                case 194 -> 280;
                case 750 -> 250;
                default -> 280;
            };
            assertEquals(boundary == 194, before.contains(east, 0));
            assertEquals(boundary != 194, after.contains(east, 0));
        }
    }

    private void check(String name, int heading, long speed, double longitude) throws IOException {
        int[] route = {-6000,0, 0,0, 800,0, 800,1000, 1500,1000, 1500,1600};
        var markers = new Moto2Route.Markers();
        markers.addSegment(756, "TURN_RIGHT", 0);
        markers.addSegment(111, "TURN_LEFT", 0);
        markers.addSegment(78, "TURN_RIGHT", 0);
        markers.addSegment(67, "CONTINUE_STRAIGHT", 0);
        markers.locateTurns(route);
        markers.addStop(1200, 1000);
        markers.addStop(1500, 1600);
        markers.addCamera(350, 0);
        var frames = Moto2Route.frame(route, markers, 0, longitude, heading, speed,
                List.of(new Moto2Route.Camera(355, 0)), null, 345, null,
                List.of(new int[]{500,0,500,-500}), List.of(new Moto2Route.RouteReport(1,800,550)),
                null, new Moto2Route.MapViewport(heading, speed));
        render(frames);
        Path expected = ROOT.resolve("tests/minimap/" + name + ".svg");
        Path actual = ROOT.resolve("build/minimap/" + name + ".svg");
        Files.createDirectories(actual.getParent());
        Files.writeString(actual, svg);
        assertTrue("Missing reference " + expected + ", inspect " + actual, Files.exists(expected));
        assertEquals("Inspect " + actual, Files.readString(expected).replace("\r\n", "\n"), svg.toString());
    }

    private void render(List<byte[]> packets) {
        ByteBuffer header = ByteBuffer.wrap(packets.get(0));
        assertEquals(0x12, header.get());
        double heading = Math.toRadians(header.getShort());
        sin = Math.sin(heading);
        cos = Math.cos(heading);
        assertEquals(1, header.getShort());
        long speed = Integer.toUnsignedLong(header.getInt());
        // Frozen reference projection. Production code independently clips and encodes the map.
        double[] profile = speed >= 1861 ? new double[]{.6332,-64.3689,.0014,1.2379,250}
                : speed >= 750 ? new double[]{.6988,-49.2233,.0013,.9466,280}
                : speed >= 194 ? new double[]{.8137,-40.3883,.001,.7767,309}
                : new double[]{1,0,0,.7282,412};
        scale = profile[0];
        shift = profile[1];
        perspective = profile[2];
        depth = profile[3];
        int r = (int) profile[4];
        svg.append("<svg xmlns='http://www.w3.org/2000/svg' width='480' height='480' viewBox='")
                .append(-r).append(" ").append(-r).append(" ").append(2*r).append(" ").append(2*r)
                .append("'>\n<circle r='").append(r).append("' fill='#101b26'/>\n");
        assertArrayEquals(new byte[]{31,0,24,10}, packets.get(1));
        assertArrayEquals(new byte[]{31,32,8,1}, packets.get(packets.size()-1));
        var bytes = new ByteArrayOutputStream();
        for (byte[] packet : packets.subList(2, packets.size()-1)) {
            assertEquals(31, packet[0]);
            assertTrue(packet.length <= 20);
            int flag = packet[1];
            assertTrue(flag >= 16 && flag <= 19);
            assertEquals(flag <= 17, bytes.size() == 0);
            bytes.write(packet, 2, packet.length-2);
            if (flag == 16 || flag == 19) {
                record(new ByteArrayInputStream(bytes.toByteArray()));
                bytes.reset();
            }
        }
        assertEquals(0, bytes.size());
        svg.append("<path transform='translate(0 ").append(Math.round(-shift/depth))
                .append(")' d='M0 -13 L10 11 0 7 -10 11Z' fill='white' stroke='#101b26' stroke-width='3'/>\n</svg>\n");
    }

    private static int varint(ByteArrayInputStream input) {
        long value = 0;
        for (int shift = 0; shift < 64; shift += 7) {
            int b = input.read();
            assertTrue("truncated varint", b >= 0);
            value |= (long)(b & 127) << shift;
            if (b < 128) return (int)value;
        }
        throw new AssertionError("oversized varint");
    }

    private static int delta(ByteArrayInputStream input) {
        int n = varint(input);
        return (n >>> 1) ^ -(n & 1);
    }

    private void record(ByteArrayInputStream input) {
        assertEquals(8, input.read());
        int type = varint(input);
        assertEquals(18, input.read());
        assertEquals(varint(input), input.available());
        int x = 0, y = 0;
        StringBuilder points = new StringBuilder();
        while (input.available() > 0) {
            x += delta(input);
            y += delta(input);
            if (type == 1) furthestNorthRemaining = Math.max(furthestNorthRemaining, y);
            double forward = x*sin + y*cos;
            double z = forward*perspective + depth;
            long right = Math.round((x*cos - y*sin)/z);
            long down = Math.round(-(forward*scale + shift)/z);
            if (type >= 1 && type <= 3) {
                if (!points.isEmpty()) points.append(" ");
                points.append(right).append(",").append(down);
                continue;
            }
            assertEquals(0, input.available());
            String color = switch (type) {
                case -55 -> "#ffffff";
                case -54 -> "#ffdc6a";
                case -53 -> "#a6b3c0";
                case -51 -> "#5595ff";
                case -48 -> "#ff635f";
                case 101 -> "#c891ff";
                default -> throw new AssertionError("unexpected marker " + type);
            };
            if (type == -53) {
                svg.append("<path d='M0 ").append(Math.round(-shift/depth)).append(" L")
                        .append(right).append(" ").append(down)
                        .append("' stroke='#a6b3c0' stroke-dasharray='4 4' stroke-width='3'/>\n");
            }
            svg.append("<circle data-type='").append(type).append("' cx='").append(right)
                    .append("' cy='").append(down).append("' r='").append(type == -54 ? 5 : 9)
                    .append("' fill='").append(color).append("' stroke='#101b26' stroke-width='2'/>\n");
        }
        if (!points.isEmpty()) {
            String color = type == 1 ? "#50e1bb" : type == 2 ? "#758799" : "#99b7ce";
            svg.append("<polyline fill='none' stroke='").append(color).append("' stroke-width='")
                    .append(type == 3 ? 2 : 8).append("' stroke-linejoin='round' points='")
                    .append(points).append("'/>\n");
        }
    }
}
