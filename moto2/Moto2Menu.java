import android.content.Context;
import android.bluetooth.BluetoothDevice;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.util.List;
import java.util.function.Consumer;

/** Binds one selected Moto II to the navigation event source. */
public final class Moto2Menu implements AutoCloseable {
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Context context;
    private final Moto2Gatt gatt;
    private final Moto2Navigation navigation;
    private boolean navigating;
    private boolean tickScheduled;
    private long nextMapFrame;
    private long nextAlert;
    private long ledPulseUntil;
    private int ledStep;
    private int displayGeneration;
    private int stopRequest;
    private boolean stopBusy;
    private boolean stopTextVisible;
    private List<Moto2StopSearch.Stop> stops = List.of();
    private int stopIndex;
    private SearchOption searchOption;
    private boolean choosingCategory;
    private boolean confirmingReplacement;

    private enum SearchOption {
        FUEL(Moto2Strings.Text.FUEL, "gas_station"),
        PARKING(Moto2Strings.Text.PARKING, "parking"),
        SAVED_PLACES(Moto2Strings.Text.SAVED_PLACES, null);

        private final Moto2Strings.Text label;
        private final String categoryId;

        SearchOption(Moto2Strings.Text label, String categoryId) {
            this.label = label;
            this.categoryId = categoryId;
        }
    }

    private static final SearchOption[] SEARCH_OPTIONS = SearchOption.values();
    private final Runnable closeStopMenu = this::closeStopMenu;
    private final Runnable stopCalculationTimeout = () -> finishStopCalculation(false);
    private final Runnable policeLedStep = this::advancePoliceLedAlert;
    private final Runnable clearCaptureSaved = this::clearCaptureSaved;
    private final Runnable tick = () -> {
        tickScheduled = false;
        refreshDisplay();
    };

    public Moto2Menu(Context context, BluetoothDevice device, boolean clearPreviousRideOnConnect, boolean waitForDevice,
            Runnable stateChanged) {
        this.context = context.getApplicationContext();
        gatt = new Moto2Gatt(context, device, waitForDevice, () -> {
            if (!isReady()) {
                displayGeneration++;
                main.removeCallbacks(clearCaptureSaved);
                closeStopMenu();
            }
            refreshDisplay();
            stateChanged.run();
        }, () -> {
            if (navigating) {
                Moto2Waze.stopNavigation();
            }
        }, () -> {
            if (navigating) {
                Moto2Waze.removeWaypoint();
            }
        }, () -> {
            if (navigating) {
                if (!choosingCategory && stops.isEmpty()) {
                    captureMinimap(context);
                } else {
                    moveStop(1);
                }
            }
        }, () -> moveStop(-1), this::confirmSearchItem);
        navigation = new Moto2Navigation(gatt, clearPreviousRideOnConnect);
    }

    private void captureMinimap(Context context) {
        int generation = displayGeneration;
        Moto2RenderLog.capture(context, Moto2Gatt.CAPTURE_MINIMAP_HEX, () -> main.post(() -> {
            if (generation == displayGeneration && navigating && gatt.isReady()
                    && !stopTextVisible) {
                navigation.showText(Moto2Strings.Text.CAPTURE_SAVED.get());
                refreshDisplay();
                main.removeCallbacks(clearCaptureSaved);
                main.postDelayed(clearCaptureSaved, 3_000);
            }
        }));
    }

    private void confirmSearchItem() {
        if (!navigating || !gatt.isReady() || stopBusy) {
            return;
        }
        if (choosingCategory) {
            searchStops();
        } else if (stops.isEmpty()) {
            choosingCategory = true;
            searchOption = SearchOption.FUEL;
            showStopText(searchOption.label.get());
        } else {
            calculateStop();
        }
    }

    private void searchStops() {
        choosingCategory = false;
        int request = ++stopRequest;
        stopBusy = true;
        showStopText(Moto2Strings.Text.SEARCHING.get());
        Consumer<List<Moto2StopSearch.Stop>> complete = results -> main.post(() -> {
            if (request != stopRequest) {
                return;
            }
            stopBusy = false;
            if (results == null || results.isEmpty()) {
                showStopText(results == null ? Moto2Strings.Text.SEARCH_FAILED.get() : Moto2Strings.Text.NO_RESULTS.get());
                return;
            }
            stops = results;
            stopIndex = 0;
            showStopText(stops.get(stopIndex).label(stopIndex + 1));
        });
        if (searchOption == SearchOption.SAVED_PLACES) {
            Moto2StopSearch.loadSavedPlaces(complete);
        } else {
            Moto2StopSearch.searchNearby(searchOption.categoryId, Moto2Waze.fuelSearchOrigin(), complete);
        }
    }

    private void calculateStop() {
        int request = ++stopRequest;
        stopBusy = true;
        Moto2StopSearch.Stop stop = stops.get(stopIndex);
        main.removeCallbacks(closeStopMenu);
        displayStopText(Moto2Strings.Text.CALCULATING.get());
        main.postDelayed(stopCalculationTimeout, 60_000);
        if (confirmingReplacement) {
            confirmingReplacement = false;
            Moto2Waze.removeWaypoint();
            awaitWaypointRemoval(request, stop, SystemClock.elapsedRealtime() + 10_000);
            return;
        }
        Moto2StopSearch.checkWaypoint(hasWaypoint -> main.post(() -> {
            if (request != stopRequest) {
                return;
            }
            if (hasWaypoint == null) {
                finishStopCalculation(false);
            } else if (hasWaypoint) {
                main.removeCallbacks(stopCalculationTimeout);
                stopBusy = false;
                confirmingReplacement = true;
                showStopText(Moto2Strings.Text.REPLACE_STOP.get());
            } else {
                addStop(request, stop);
            }
        }));
    }

    private void awaitWaypointRemoval(int request, Moto2StopSearch.Stop stop, long deadline) {
        if (request != stopRequest) {
            return;
        }
        Moto2StopSearch.checkWaypoint(hasWaypoint -> main.post(() -> {
            if (request != stopRequest) {
                return;
            }
            if (hasWaypoint == null || SystemClock.elapsedRealtime() >= deadline) {
                finishStopCalculation(false);
            } else if (!hasWaypoint && Moto2StopSearch.canAddWaypoint()) {
                addStop(request, stop);
            } else {
                main.postDelayed(() -> awaitWaypointRemoval(request, stop, deadline), 250);
            }
        }));
    }

    private void addStop(int request, Moto2StopSearch.Stop stop) {
        Moto2StopSearch.addWaypoint(stop, success -> main.post(() -> {
            if (request == stopRequest) {
                finishStopCalculation(success);
            }
        }));
    }

    private void finishStopCalculation(boolean success) {
        closeStopMenu();
        if (!navigating || !gatt.isReady()) {
            return;
        }
        pulseLed(success);
        if (!success) {
            showStopText(Moto2Strings.Text.ROUTE_ERROR.get());
        }
    }

    private void pulseLed(boolean green) {
        if (!gatt.isReady()) {
            return;
        }
        main.removeCallbacks(policeLedStep);
        ledPulseUntil = SystemClock.elapsedRealtime() + 2_000;
        byte full = (byte) 0xff;
        gatt.enqueue(new byte[]{0x26, 0x05, green ? 0 : full, green ? full : 0,
                0x00, 0x01, 0x00});
    }

    private void moveStop(int direction) {
        if (stopBusy || confirmingReplacement) {
            return;
        }
        if (choosingCategory) {
            int index = Math.floorMod(searchOption.ordinal() + direction, SEARCH_OPTIONS.length);
            searchOption = SEARCH_OPTIONS[index];
            showStopText(searchOption.label.get());
            return;
        }
        if (stops.isEmpty()) {
            return;
        }
        stopIndex = Math.floorMod(stopIndex + direction, stops.size());
        showStopText(stops.get(stopIndex).label(stopIndex + 1));
    }

    private void showStopText(String text) {
        main.removeCallbacks(closeStopMenu);
        displayStopText(text);
        main.postDelayed(closeStopMenu, 10_000);
    }

    private void displayStopText(String text) {
        stopTextVisible = true;
        main.removeCallbacks(clearCaptureSaved);
        navigation.showText(text);
        refreshDisplay();
    }

    private void closeStopMenu() {
        main.removeCallbacks(closeStopMenu);
        main.removeCallbacks(stopCalculationTimeout);
        stopRequest++;
        stopBusy = false;
        choosingCategory = false;
        confirmingReplacement = false;
        stops = List.of();
        if (stopTextVisible) {
            stopTextVisible = false;
            navigation.clearText();
        }
    }

    public void connect() {
        gatt.connect();
    }

    public boolean isReady() {
        return gatt.isReady();
    }

    int deviceBattery() { return gatt.deviceBattery(); }
    String hardwareVersion() { return gatt.hardwareVersion(); }
    String firmwareVersion() { return gatt.firmwareVersion(); }

    void clearSpeedLimit() {
        navigation.sendSpeedLimit(0);
    }

    public boolean isConnecting() {
        return gatt.isConnecting();
    }

    boolean sendRawBle(byte[] payload) {
        if (!gatt.isReady()) {
            return false;
        }
        gatt.enqueue(payload);
        return true;
    }

    void pulsePressureEmergency(boolean ledOn) {
        gatt.pulsePressureEmergency(ledOn);
    }

    void clearPressureEmergency() {
        gatt.clearPressureEmergency();
    }

    private boolean alertPolice() {
        if (!gatt.isReady()) {
            return false;
        }
        main.removeCallbacks(policeLedStep);
        ledStep = 0;
        advancePoliceLedAlert();
        return true;
    }

    private void advancePoliceLedAlert() {
        if (!gatt.isReady()) {
            return;
        }
        if (ledStep == 8) {
            gatt.enqueue(new byte[]{0x26, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00});
            return;
        }
        boolean blue = ledStep % 2 == 0;
        byte redChannel = blue ? 0 : (byte) 0xff;
        byte blueChannel = blue ? (byte) 0xff : 0;
        gatt.enqueue(new byte[]{0x26, 0x01, redChannel, 0x00, blueChannel, 0x01, 0x00});
        if (blue) {
            gatt.enqueue(new byte[]{0x23, 0x01, 0x14, 0x05});
        }
        ledStep++;
        main.postDelayed(policeLedStep, 500);
    }

    /** Called on the main thread when the navigation session starts or ends. */
    public void setNavigating(boolean active) {
        if (active == navigating) {
            return;
        }
        navigating = active;
        displayGeneration++;
        if (!active) {
            main.removeCallbacks(clearCaptureSaved);
            closeStopMenu();
            navigation.clearText();
        }
        nextMapFrame = 0;
        navigation.setNavigating(active);
        refreshDisplay();
    }

    private void clearCaptureSaved() {
        navigation.clearText();
    }

    public void finishTrip(double meters, long durationMillis) {
        setNavigating(false);
        navigation.sendTripSummary(meters, durationMillis);
    }

    private void refreshDisplay() {
        long now = SystemClock.elapsedRealtime();
        boolean sendMap = navigating && now >= nextMapFrame && gatt.canQueueMinimap();
        var instruction = Moto2Waze.currentInstruction();
        double totalMeters = Moto2Waze.totalMeters();
        navigation.update(now, instruction, Moto2Settings.read(context, Moto2Settings.SHOW_SPEED_LIMIT),
                Moto2Waze.speedLimitCmPerSecond(),
                totalMeters, Moto2Waze.tripMeters(), Moto2Waze.tripDurationMillis(now), Moto2Waze.remainingMinutes(),
                Moto2Waze.remainingMeters(), Moto2Waze.routeProgress(),
                Moto2Waze.routeStageIndex(), Moto2Waze.routeStageCount());
        if (sendMap) {
            var frame = Moto2Waze.minimapFrame(() -> {
                if (now < nextAlert) {
                    return false;
                }
                navigation.alertRadar();
                nextAlert = now + 1_000;
                return true;
            }, () -> {
                if (now < nextAlert || now < ledPulseUntil || !alertPolice()) {
                    return false;
                }
                nextAlert = now + 4_500;
                return true;
            }, Moto2Waze.currentSpeedMetersPerSecond(now));
            for (byte[] packet : frame) {
                gatt.enqueue(packet);
            }
            if (!frame.isEmpty()) {
                navigation.sendTotalDistance(totalMeters);
            }
            nextMapFrame = now + 1_000;
        }
        if (navigating && gatt.isReady()) {
            int alert = Moto2Waze.maneuverAlert(instruction, now >= nextAlert);
            if (alert > 0) {
                navigation.alertManeuver(alert);
                nextAlert = now + 1_000;
            }
            if (!tickScheduled) {
                tickScheduled = main.postDelayed(tick, 1_000);
            }
        } else {
            main.removeCallbacks(tick);
            tickScheduled = false;
        }
    }

    @Override public void close() {
        main.removeCallbacks(policeLedStep);
        setNavigating(false);
        gatt.disconnect();
    }
}


