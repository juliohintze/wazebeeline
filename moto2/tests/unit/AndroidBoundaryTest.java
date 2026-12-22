import android.bluetooth.*;
import android.content.*;
import android.location.Location;
import android.os.Handler;
import com.waze.moto2.Moto2ConnectionService;
import java.lang.reflect.Field;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.time.*;
import java.util.*;
import org.junit.*;
import org.junit.rules.TemporaryFolder;
import static org.junit.Assert.*;

public class AndroidBoundaryTest {
    @Rule public TemporaryFolder temp = new TemporaryFolder();

    private static Field field(Class<?> type, String name) throws Exception {
        Field f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    private final Context context = new Context();
    private final BluetoothGatt link = new BluetoothGatt();
    private final BluetoothGattDescriptor cccd = new BluetoothGattDescriptor();
    private final BluetoothGattCharacteristic writer = new BluetoothGattCharacteristic();

    private Moto2Gatt transport() throws Exception {
        Moto2Gatt g = new Moto2Gatt(context, null, false, () -> {}, null, null, null, null, null);
        field(Moto2Gatt.class, "session").set(g, link);
        field(Moto2Gatt.class, "writer").set(g, writer);
        return g;
    }

    private Moto2Gatt readyTransport() throws Exception {
        var g = transport();
        field(Moto2Gatt.class, "ready").setBoolean(g, true);
        return g;
    }

    private final BluetoothGattCharacteristic notifier = new BluetoothGattCharacteristic() {
        @Override public UUID getUuid() {
            return UUID.fromString("c5d70003-c45d-4f12-8693-7ef838e96446");
        }
    };
    private final byte[] firmware = {1, 3, 0, 0, 1};
    private final byte[] open = {13, 5, 6};

    @Test public void NAV01_onlyCurrentFirmwareOpensOnce() throws Exception {
        var g = readyTransport();
        g.openNavigationOnConnect();
        g.onCharacteristicChanged(new BluetoothGatt(), notifier, firmware);
        g.onCharacteristicChanged(link, notifier, new byte[]{1, 4, 3, 0});
        g.onCharacteristicChanged(link, notifier, new byte[]{2, 0, 9, 6, 2});
        g.onCharacteristicChanged(link, notifier, new byte[]{4, 3, 1, 1});
        assertTrue(link.writes.isEmpty());
        assertTrue(g.canQueueMinimap());
        g.onCharacteristicChanged(link, notifier, firmware);
        assertArrayEquals(open, link.writes.get(0));
        g.onCharacteristicWrite(link, writer, 0);
        g.onCharacteristicChanged(link, notifier, firmware);
        assertEquals(0, ((Handler)field(Moto2Gatt.class, "main").get(g)).fireDelay(1000));
        assertEquals(1, link.writes.size());
    }

    @Test public void NAV01_earlyFirmwareAllowsImmediateOpen() throws Exception {
        var g = readyTransport();
        g.onCharacteristicChanged(link, notifier, firmware);
        assertTrue(link.writes.isEmpty());
        g.openNavigationOnConnect();
        assertArrayEquals(open, link.writes.get(0));
    }

    @Test public void NAV01_cancelBeforeFirmwareOrWhileQueued() throws Exception {
        for (int scenario = 0; scenario < 3; scenario++) {
            link.writes.clear();
            var g = readyTransport();
            var nav = new Moto2Navigation(g, false);
            nav.setNavigating(true);
            nav.update(0, Optional.empty(), false, 0, 0, 0, 0, -1, -1, -1, 0, 1);
            if (scenario == 0) g.onCharacteristicChanged(link, notifier, firmware);
            if (scenario == 2) g.disconnect();
            else nav.setNavigating(false);
            g.onCharacteristicChanged(link, notifier, firmware);
            for (int i = 0; i < 30 && g.isReady() && !g.canQueueMinimap(); i++)
                g.onCharacteristicWrite(link, writer, 0);
            assertTrue(!g.isReady() || g.canQueueMinimap());
            assertFalse(link.writes.stream().anyMatch(p -> Arrays.equals(p, open)));
        }
    }

    @Test public void BLE01_staleFailureAndSuccess() throws Exception {
        var g = transport();
        g.onDescriptorWrite(new BluetoothGatt(), cccd, 0);
        assertFalse(g.isReady());
        assertTrue(link.writes.isEmpty());
        g.onDescriptorWrite(link, cccd, 1);
        assertTrue(link.closed);
        g.onDescriptorWrite(link, cccd, 0);
        assertFalse(g.isReady());
    }

    @Test public void BLE01_BLE04_versionsThenBatteryWithoutDeviceBatteryService() throws Exception {
        context.battery.percentage = 87;
        var g = transport();
        g.onDescriptorWrite(link, cccd, 0);
        assertTrue(g.isReady());
        assertEquals(1, link.writes.size());
        assertArrayEquals(new byte[]{1}, link.writes.get(0));
        g.onCharacteristicWrite(link, writer, 0);
        assertArrayEquals(new byte[]{2}, link.writes.get(1));
        g.onCharacteristicWrite(link, writer, 0);
        assertArrayEquals(new byte[]{12,87}, link.writes.get(2));
    }

    @Test public void BLE02_batteryReadSerializesQueuedWrites() throws Exception {
        var g = transport();
        var battery = new BluetoothGattCharacteristic();
        field(Moto2Gatt.class, "batteryLevel").set(g, battery);
        g.onDescriptorWrite(link, cccd, 0);
        assertEquals(0, link.reads);
        assertFalse(g.canQueueMinimap());
        g.onCharacteristicWrite(link, writer, 0);
        assertEquals(1, link.reads);
        byte[] frame = {31, 0, 24, 10};
        g.enqueue(frame);
        frame[0] = 0;
        g.onCharacteristicRead(new BluetoothGatt(), battery, new byte[]{42}, 0);
        g.onCharacteristicRead(link, writer, new byte[]{42}, 0);
        assertEquals(1, link.writes.size());
        assertFalse(g.canQueueMinimap());
        g.onCharacteristicRead(link, battery, new byte[0], 1);
        assertArrayEquals(new byte[]{2}, link.writes.get(1));
        for (int i = 2; i <= 5; i++) {
            assertFalse(g.canQueueMinimap());
            assertEquals(i, link.writes.size());
            g.onCharacteristicWrite(link, writer, 0);
        }
        assertArrayEquals(new byte[]{31,0,24,10}, link.writes.get(4));
        assertTrue(g.canQueueMinimap());
        assertEquals(0, ((Handler)field(Moto2Gatt.class, "main").get(g)).fireDelay(5000));
    }

    @Test public void BLE02_stalledReadOrWriteClosesSession() throws Exception {
        for (boolean reading : new boolean[]{false, true}) {
            var g = transport();
            var session = new BluetoothGatt();
            field(Moto2Gatt.class, "session").set(g, session);
            var battery = new BluetoothGattCharacteristic();
            field(Moto2Gatt.class, "batteryLevel").set(g, battery);
            g.onDescriptorWrite(session, cccd, 0);
            if (reading) g.onCharacteristicWrite(session, writer, 0);
            assertEquals(reading ? 1 : 0, session.reads);
            assertFalse(session.closed);
            var handler = (Handler)field(Moto2Gatt.class, "main").get(g);
            assertEquals(1, handler.fireDelay(5000));
            assertTrue(session.closed);
            g.onCharacteristicWrite(session, writer, 0);
            g.onCharacteristicRead(session, battery, new byte[]{42}, 0);
            assertFalse(g.isReady());
            assertFalse(g.canQueueMinimap());
            assertEquals(1, session.writes.size());
        }
    }

    @Test public void CON06_BLE02_reconnectDiscardsOldQueueAndCallbacks() throws Exception {
        var g = transport();
        g.onDescriptorWrite(link, cccd, 0);
        g.enqueue(new byte[]{99});
        g.onConnectionStateChange(link, 133, 0);
        assertTrue(link.closed);
        assertFalse(g.isReady());
        var handler = (Handler)field(Moto2Gatt.class, "main").get(g);
        assertEquals(0, handler.fireDelay(5000));
        var next = new BluetoothGatt();
        field(Moto2Gatt.class, "session").set(g, next);
        field(Moto2Gatt.class, "writer").set(g, writer);
        g.onDescriptorWrite(next, cccd, 0);
        g.onConnectionStateChange(link, 0, 0);
        g.onCharacteristicWrite(link, writer, 0);
        assertTrue(g.isReady());
        assertEquals(1, next.writes.size());
        assertArrayEquals(new byte[]{1}, next.writes.get(0));
        for (int i = 0; i < 4; i++) g.onCharacteristicWrite(next, writer, 0);
        assertEquals(4, next.writes.size());
        assertTrue(g.canQueueMinimap());
        assertFalse(next.closed);
    }

    @Test public void TPM07_TPM08_acknowledgmentCancelsQueuedBeepsAndPrioritizesLedOff() throws Exception {
        var g = transport();
        g.onDescriptorWrite(link, cccd, 0);
        for (int i = 0; i < 4; i++) g.onCharacteristicWrite(link, writer, 0);
        assertTrue(g.canQueueMinimap());
        g.pulsePressureEmergency(true);
        assertArrayEquals(new byte[]{38,1,-1,0,0,1,0}, link.writes.get(4));
        g.pulsePressureEmergency(false);
        g.pulsePressureEmergency(true);
        g.onCharacteristicWrite(link, writer, 0);
        assertArrayEquals(new byte[]{35,1,20,5}, link.writes.get(5));
        g.enqueue(new byte[]{99});
        g.pulsePressureEmergency(true);
        g.clearPressureEmergency();
        g.onCharacteristicWrite(link, writer, 0);
        assertArrayEquals(new byte[]{38,0,0,0,0,1,0}, link.writes.get(6));
        g.onCharacteristicWrite(link, writer, 0);
        assertArrayEquals(new byte[]{99}, link.writes.get(7));
        g.onCharacteristicWrite(link, writer, 0);
        assertEquals(8, link.writes.size());
        assertTrue(g.canQueueMinimap());
    }

    @Test public void BLE03_leapDayAndQuarterHours() {
        var time = ZonedDateTime.parse("2024-02-29T23:59:58.500+05:45");
        assertArrayEquals(new byte[]{-24,7,2,29,23,59,58,4,-128,0}, Moto2Gatt.currentTimeValue(time));
        assertArrayEquals(new byte[]{23,-1}, Moto2Gatt.localTimeValue(time));
        assertArrayEquals(new byte[]{-12,-1}, Moto2Gatt.localTimeValue(time.withZoneSameInstant(ZoneOffset.ofHours(-3))));
    }

    @Test public void BLE06_localMonth() {
        assertArrayEquals(new byte[]{7,10,1}, Moto2Gatt.vehicle(Month.DECEMBER));
        assertArrayEquals(new byte[]{7,10,0}, Moto2Gatt.vehicle(Month.JANUARY));
        assertArrayEquals(new byte[]{7,10,0}, Moto2Gatt.vehicle(Month.NOVEMBER));
    }

    @Test public void CON01_devicePrefix() {
        assertTrue(Moto2Waze.isMoto2("Moto II 123"));
        assertFalse(Moto2Waze.isMoto2("My Moto II"));
        assertFalse(Moto2Waze.isMoto2(null));
    }

    @Test public void CON06_serviceLifetime() throws Exception {
        Field active = field(Moto2ConnectionService.class, "active");
        assertFalse(Moto2Waze.shouldKeepWazeAlive());
        try {
            active.set(null, true);
            assertTrue(Moto2Waze.shouldKeepWazeAlive());
        } finally {
            active.set(null, false);
        }
        assertFalse(Moto2Waze.shouldKeepWazeAlive());
    }

    @Test public void NAV11_VIA01_VIA02_remotePauseIgnoresDuplicatesAndPausedTravel() throws Exception {
        var g = readyTransport();
        byte[] pause = {4,8,0}, resume = {4,7,0};
        long saved = android.os.SystemClock.now;
        Map<Field,Object> previous = new HashMap<>();
        for (String key : List.of("tripStartMillis", "pausedAt", "pausedMillis", "activeSince",
                "lastFixMillis", "lastSpeed", "routeFix", "lastWazeFixMillis", "totalMeters", "tripMeters")) {
            Field f = field(Moto2Waze.class, key);
            previous.put(f, f.get(null));
        }
        try {
            g.onCharacteristicChanged(link, notifier, pause);
            assertFalse(Moto2Waze.isTripPaused());
            field(Moto2Waze.class, "tripStartMillis").setLong(null, 1000);
            field(Moto2Waze.class, "activeSince").setLong(null, 1000);
            field(Moto2Waze.class, "routeFix").set(null, null);
            field(Moto2Waze.class, "lastFixMillis").setLong(null, -1);
            double start = Moto2Waze.tripMeters(), total = Moto2Waze.totalMeters();
            Moto2Waze.onLocation(new Location(1000, 0, 10, 1));
            Moto2Waze.onLocation(new Location(2000, 0, 10, 1));
            android.os.SystemClock.now = 2000;
            g.onCharacteristicChanged(link, notifier, pause);
            android.os.SystemClock.now = 3000;
            g.onCharacteristicChanged(link, notifier, pause);
            g.onCharacteristicChanged(link, notifier, new byte[]{4,7,1});
            Moto2Waze.onLocation(new Location(3000, 0, 10, 1));
            assertEquals(1000, Moto2Waze.tripDurationMillis(4000));
            assertEquals(start + 10, Moto2Waze.tripMeters(), 0.001);
            android.os.SystemClock.now = 4000;
            g.onCharacteristicChanged(link, notifier, resume);
            g.onCharacteristicChanged(link, notifier, resume);
            for (long t : new long[]{3500, 4100, 5100}) Moto2Waze.onLocation(new Location(t, 0, 10, 1));
            assertEquals(2100, Moto2Waze.tripDurationMillis(5100));
            assertEquals(start + 20, Moto2Waze.tripMeters(), 0.001);
            assertEquals(total + 20, Moto2Waze.totalMeters(), 0.001);
        } finally {
            android.os.SystemClock.now = saved;
            for (var entry : previous.entrySet()) entry.getKey().set(null, entry.getValue());
        }
    }

    @Test public void NAV11_ALT01_ALT03_ALT04_TPM07_cancelOnlyQueuedRouteAlerts() throws Exception {
        var g = readyTransport();
        g.enqueue(new byte[]{0x24,0});
        var nav = new Moto2Navigation(g, false);
        nav.alertManeuver(2);
        nav.alertRadar();
        g.enqueue(new byte[]{0x23,1,20,5});
        g.enqueue(new byte[]{0x26,1,-1,0,0,1,0});
        g.pulsePressureEmergency(true);
        g.cancelRouteAlerts();
        var queue = (Deque<?>)field(Moto2Gatt.class, "queue").get(g);
        assertEquals(2, queue.size());
        assertSame(field(Moto2Gatt.class, "PRESSURE_FLASH").get(null), queue.getFirst());
        assertSame(field(Moto2Gatt.class, "PRESSURE_BEEP").get(null), queue.getLast());
    }

    @Test public void GPS01_fallbackWindow() {
        assertFalse(Moto2Waze.acceptsFallback(0,4000,1000,true,true));
        assertTrue(Moto2Waze.acceptsFallback(0,4001,1000,true,true));
        assertFalse(Moto2Waze.acceptsFallback(0,4001,1000,false,true));
        assertFalse(Moto2Waze.acceptsFallback(0,4001,1000,true,false));
        assertFalse(Moto2Waze.acceptsFallback(-1,4001,1000,true,true));
    }

    @Test public void DST07_transientInactivityKeepsTrip() throws Exception {
        Field start = field(Moto2Waze.class, "tripStartMillis");
        Field deferred = field(Moto2Waze.class, "deferredTripEnd");
        start.setLong(null, 1000);
        try {
            Moto2Waze.onWaypointSkipStarted();
            Moto2Waze.onNavigationStateChanged(false);
            assertEquals(10000, Handler.delay);
            assertEquals(10000, deferred.getLong(null));
            Moto2Waze.onNavigationStateChanged(true);
            assertEquals(-1, deferred.getLong(null));
            assertEquals(1000, start.getLong(null));
        } finally {
            start.setLong(null, -1);
            deferred.setLong(null, -1);
            field(Moto2Waze.class, "waypointSkipDeadline").setLong(null, -1);
        }
    }

    @Test public void NAV06_recalculation() throws Exception {
        int[] route = {0,0,10000,0};
        Field distance = field(Moto2Waze.class, "routeDistanceRemaining");
        Moto2Waze.onRoute(route, new Moto2Route.Markers(), "a", 1000);
        Moto2Waze.onRouteDistanceRemaining(700);
        Moto2Waze.onRouteGeometry(route.clone());
        assertEquals(700, distance.getInt(null));
        Moto2Waze.onRoute(route, new Moto2Route.Markers(), "b", 1000);
        assertEquals(-1, distance.getInt(null));
        Moto2Waze.onRouteDistanceRemaining(500);
        assertEquals(500, distance.getInt(null));
        Moto2Waze.onRoute(route, new Moto2Route.Markers(), "b", 900);
        assertEquals(-1, distance.getInt(null));
    }

    @Test public void MAP04_predictionAndSilence() {
        var p = new Moto2MinimapPosition();
        int[] route = {0,0,10000,0};
        for (int i=0; i<=8; i++) {
            long now = i*1000;
            p.update(new Location(now, i<=3 ? i*10/111195.0 : 1, 10, i<=3 ? 5 : 100), now, route);
            if (i==4) {
                assertTrue(p.isEstimating());
                assertEquals(40, p.position(now,route).latitude()*111195, 1);
            }
        }
        assertFalse(p.position(8000,route).moving());
        assertEquals(80, p.position(8000,route).latitude()*111195, 1);
        assertEquals(30, p.position(10000,route).latitude()*111195, 1);
    }

    @Test public void DBG01_rotateFiles() throws Exception {
        var dir = temp.newFolder();
        for (int i=1; i<=52; i++) Moto2RenderLog.save(dir, ""+i);
        var names = dir.list();
        Arrays.sort(names);
        assertEquals(50,names.length);
        assertEquals("3",Files.readString(dir.toPath().resolve(names[0])));
        assertEquals("52",Files.readString(dir.toPath().resolve(names[49])));
    }

    @Test public void DBG02_captureWindow() {
        var frames = new ArrayDeque<String>();
        for (int i=1; i<=25; i++) Moto2RenderLog.remember(frames,""+i);
        assertEquals(20,frames.size());
        assertEquals("6",frames.getFirst());
        assertEquals("25",frames.getLast());
    }

    private BroadcastReceiver receiver() throws Exception {
        return (BroadcastReceiver) field(Moto2Waze.class,"diagnosticReceiver").get(null);
    }

    @Test public void DBG03_validateBeforeConnection() throws Exception {
        var receiver = receiver();
        var i = new Intent();
        i.action = "com.waze.moto2.SEND_BLE";
        for (String hex : List.of("A","zz","FF".repeat(21),"")) {
            i.hex = hex;
            receiver.onReceive(context,i);
            assertTrue(receiver.message.contains("1 to 20"));
        }
        i.hex = "aF ".repeat(20);
        receiver.onReceive(context,i);
        assertEquals("Moto II disconnected",receiver.message);
    }

    @Test public void DBG04_routeDelay() throws Exception {
        var receiver = receiver();
        var i = new Intent();
        i.action = "com.waze.moto2.START_SAVED_ROUTE";
        for (int delay : new int[]{-1,60001,0,60000}) {
            Handler.delay = -1;
            i.delay = delay;
            receiver.onReceive(context,i);
            if (delay == 0 || delay == 60000) {
                assertTrue(receiver.message.contains("index 2"));
                assertEquals(delay,Handler.delay);
            } else {
                assertEquals(0,receiver.code);
                assertEquals(-1,Handler.delay);
            }
        }
    }

    @Test public void UI01_distinctIcons() {
        var canvas = new android.graphics.Canvas();
        Moto2Settings.icon().draw(canvas);
        Moto2Settings.tpmsIcon().draw(canvas);
        assertEquals(List.of(0xff000000,0xffffcf00,0xffff3839,0xffffffff),canvas.colors);
    }

    @Test public void UI02_englishFallback() {
        assertEquals("Fuel stations", Moto2Strings.Text.FUEL.get());
    }

    @Test public void UI02_NAV11_MAP07_labelsFollowWazeLanguage() {
        try {
            com.waze.settings.SettingsNativeManager.locale = "pt_BR";
            assertLabels("Pausar", "Despausar", "Copiar latitude e longitude",
                    "Latitude e longitude", "Não foi possível copiar as coordenadas");
            for (String locale : new String[]{"en-US", "fr", null}) {
                com.waze.settings.SettingsNativeManager.locale = locale;
                assertLabels("Pause", "Resume", "Copy latitude and longitude",
                        "Latitude and longitude", "Couldn’t copy coordinates");
            }
        } finally {
            com.waze.settings.SettingsNativeManager.locale = null;
        }
    }

    private void assertLabels(String pause, String resume, String copy, String clip, String error) {
        assertEquals(pause, Moto2Strings.Text.PAUSE.get());
        assertEquals(resume, Moto2Strings.Text.RESUME.get());
        assertEquals(copy, Moto2Waze.beelineText("COPY_COORDINATES"));
        assertEquals(clip, Moto2Strings.Text.COORDINATES.get());
        assertEquals(error, Moto2Strings.Text.COPY_COORDINATES_FAILED.get());
    }

    @Test public void UI03_preferences() {
        Map<String,Boolean> saved = new HashMap<>(), pending = new HashMap<>();
        context.prefs = (SharedPreferences) Proxy.newProxyInstance(getClass().getClassLoader(),
                new Class[]{SharedPreferences.class,SharedPreferences.Editor.class}, (proxy,method,args) -> {
                    return switch (method.getName()) {
                        case "edit" -> proxy;
                        case "putBoolean" -> { pending.put((String)args[0],(Boolean)args[1]); yield proxy; }
                        case "apply" -> { saved.putAll(pending); pending.clear(); yield null; }
                        case "getBoolean" -> saved.getOrDefault(args[0],(Boolean)args[1]);
                        default -> throw new AssertionError(method);
                    };
                });
        assertFalse(Moto2Settings.read(context,"auto_connect"));
        assertFalse(Moto2Settings.read(context,"show_speed_limit"));
        Moto2Settings.write(context,"show_speed_limit",true);
        Context reopened = new Context();
        reopened.prefs = context.prefs;
        assertTrue(Moto2Settings.read(reopened,"show_speed_limit"));
        assertFalse(Moto2Settings.read(reopened,"auto_connect"));
    }
}
