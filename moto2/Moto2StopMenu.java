import java.util.List;
import java.util.function.Consumer;

/** One search and waypoint flow, serialized on the UI thread. */
abstract class Moto2StopMenu {
    abstract boolean active();
    abstract long now();
    abstract void post(Runnable task);
    abstract void delay(Runnable task, long millis);
    abstract void cancel(Runnable task);
    abstract void display(String text);
    abstract void clearText();
    abstract void pulseLed(boolean green);
    abstract void searchNearby(String category, Consumer<List<Moto2StopSearch.Stop>> complete);
    abstract void loadSavedPlaces(Consumer<List<Moto2StopSearch.Stop>> complete);
    abstract void checkWaypoint(Consumer<Boolean> complete);
    abstract boolean canAddWaypoint();
    abstract void removeWaypoint();
    abstract void addWaypoint(Moto2StopSearch.Stop stop, Consumer<Boolean> complete);

    final boolean visible() { return stopTextVisible; }
    final boolean selecting() { return choosingCategory || !stops.isEmpty(); }

    private void show(String text) {
        cancel(scrollResult);
        stopTextVisible = true;
        display(text);
    }

    private int stopRequest;
    private boolean stopBusy;
    private boolean stopTextVisible;
    private List<Moto2StopSearch.Stop> stops = List.of();
    private int stopIndex;
    private SearchOption searchOption;
    private boolean choosingCategory;
    private boolean confirmingReplacement;

    private enum SearchOption {
        FUEL(Moto2Strings.Text.FUEL, Moto2StopSearch.FUEL_CATEGORY),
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
    private final Runnable closeStopMenu = this::close;
    private final Runnable stopCalculationTimeout = () -> finishStopCalculation(false);

    final void confirm() {
        if (!active() || stopBusy) {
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
        Consumer<List<Moto2StopSearch.Stop>> complete = results -> post(() -> {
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
            showResult();
        });
        if (searchOption == SearchOption.SAVED_PLACES) {
            loadSavedPlaces(complete);
        } else {
            searchNearby(searchOption.categoryId, complete);
        }
    }

    private void calculateStop() {
        int request = ++stopRequest;
        stopBusy = true;
        Moto2StopSearch.Stop stop = stops.get(stopIndex);
        cancel(closeStopMenu);
        show(Moto2Strings.Text.CALCULATING.get());
        delay(stopCalculationTimeout, 60_000);
        if (confirmingReplacement) {
            confirmingReplacement = false;
            removeWaypoint();
            awaitWaypointRemoval(request, stop, now() + 10_000);
            return;
        }
        checkWaypoint(hasWaypoint -> post(() -> {
            if (request != stopRequest) {
                return;
            }
            if (hasWaypoint == null) {
                finishStopCalculation(false);
            } else if (hasWaypoint) {
                cancel(stopCalculationTimeout);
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
        checkWaypoint(hasWaypoint -> post(() -> {
            if (request != stopRequest) {
                return;
            }
            if (hasWaypoint == null || now() >= deadline) {
                finishStopCalculation(false);
            } else if (!hasWaypoint && canAddWaypoint()) {
                addStop(request, stop);
            } else {
                delay(() -> awaitWaypointRemoval(request, stop, deadline), 250);
            }
        }));
    }

    private void addStop(int request, Moto2StopSearch.Stop stop) {
        addWaypoint(stop, success -> post(() -> {
            if (request == stopRequest) {
                finishStopCalculation(success);
            }
        }));
    }

    private void finishStopCalculation(boolean success) {
        close();
        if (!active()) {
            return;
        }
        pulseLed(success);
        if (!success) {
            showStopText(Moto2Strings.Text.ROUTE_ERROR.get());
        }
    }

    final void move(int direction) {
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
        showResult();
    }

    private String resultLabel;
    private long resultSince;
    private final Runnable scrollResult = this::advanceResult;

    private void showResult() {
        resultLabel = stops.get(stopIndex).label(stopIndex + 1);
        resultSince = now();
        int extra = resultLabel.length() - Moto2Strings.DISPLAY_LIMIT;
        if (extra <= 0) {
            showStopText(resultLabel);
            return;
        }
        cancel(closeStopMenu);
        advanceResult();
        delay(closeStopMenu, Math.max(10_000L, (extra + 3L) * 1_000));
    }

    private void advanceResult() {
        show(Moto2Info.scroll(resultLabel, now() - resultSince));
        delay(scrollResult, 1_000);
    }

    private void showStopText(String text) {
        cancel(closeStopMenu);
        show(text);
        delay(closeStopMenu, 10_000);
    }

    final void close() {
        cancel(scrollResult);
        cancel(closeStopMenu);
        cancel(stopCalculationTimeout);
        stopRequest++;
        stopBusy = false;
        choosingCategory = false;
        confirmingReplacement = false;
        stops = List.of();
        if (stopTextVisible) {
            stopTextVisible = false;
            clearText();
        }
    }
}
