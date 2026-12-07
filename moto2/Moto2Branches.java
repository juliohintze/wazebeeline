import android.app.Activity;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

/** Resolves short side roads from the native Waze map as the minimap advances. */
final class Moto2Branches {
    private static final double METERS_PER_MICRODEGREE = 0.111195;
    private static final int PREFETCH_RADIUS = 305;
    private static final int SAMPLES = 12;
    private static final int MAX_VISIBLE = 12;
    private static final int MAX_PENDING = 3;
    private static final int RETRY_MS = 15_000;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<Junction, Result> results = new LinkedHashMap<>();
    private final Moto2RoadTypes roadTypes = new Moto2RoadTypes();
    private List<Junction> junctions = List.of();
    private int[] route;
    private final Map<Junction, Batch> pending = new LinkedHashMap<>();
    private long nextQuery;
    private Method nearest;

    private record Coord(int lat, int lon) {
        double eastScale() {
            return METERS_PER_MICRODEGREE * Math.cos(Math.toRadians(lat / 1_000_000.0));
        }

        double distance(Coord other) {
            return Math.hypot((other.lat - lat) * METERS_PER_MICRODEGREE,
                    (other.lon - lon) * eastScale());
        }

        Coord interpolate(Coord other, double fraction) {
            return new Coord(lat + (int) Math.round((other.lat - lat) * fraction),
                    lon + (int) Math.round((other.lon - lon) * fraction));
        }
    }

    private record Junction(Coord before, Coord center, Coord after) {}
    private record Road(long key, List<Coord> shape) {}
    private record Branch(long key, int[] shape) {}
    private record Result(List<Branch> branches, long retryAt) {}
    private static final class Batch {
        final Junction junction;
        final Road[] lines = new Road[SAMPLES + 2];
        int remaining = lines.length;
        final long deadline;

        Batch(Junction junction, long deadline) {
            this.junction = junction;
            this.deadline = deadline;
        }
    }

    List<int[]> update(Activity owner, int[] points, double latitude, double longitude, long now,
            Moto2Route.MapViewport viewport) {
        return update(owner, points, latitude, longitude, now, viewport, true);
    }

    void prefetch(Activity owner, int[] points, double latitude, double longitude, long now,
            Moto2Route.MapViewport viewport) {
        update(owner, points, latitude, longitude, now, viewport, false);
    }

    private List<int[]> update(Activity owner, int[] points, double latitude, double longitude, long now,
            Moto2Route.MapViewport viewport, boolean collectVisible) {
        if (route != points) {
            if (!Arrays.equals(route, points)) {
                results.clear();
                pending.clear();
                nextQuery = 0;
                junctions = junctions(points);
            }
            route = points;
        }
        Coord position = new Coord((int) Math.round(latitude * 1_000_000),
                (int) Math.round(longitude * 1_000_000));
        pending.values().removeIf(batch -> {
            if (now < batch.deadline) {
                return false;
            }
            results.put(batch.junction, new Result(List.of(), now + RETRY_MS));
            return true;
        });
        var nearby = new ArrayList<Junction>();
        double eastScale = position.eastScale();
        for (Junction junction : junctions) {
            if (position.distance(junction.center) <= PREFETCH_RADIUS
                    || viewport.contains((junction.center.lon - position.lon) * eastScale,
                            (junction.center.lat - position.lat) * METERS_PER_MICRODEGREE)) {
                nearby.add(junction);
            }
        }
        nearby.sort(java.util.Comparator.comparingDouble(junction -> position.distance(junction.center)));
        var visible = new ArrayList<int[]>();
        var candidates = new ArrayList<Junction>();
        for (Junction junction : nearby) {
            Result result = results.get(junction);
            if (!pending.containsKey(junction) && (result == null || now >= result.retryAt)) {
                candidates.add(junction);
            }
            if (collectVisible && result != null) {
                for (Branch branch : result.branches) {
                    int[] shape = branch.shape;
                    int end = shape.length - 2;
                    if (visible.size() < MAX_VISIBLE
                            && viewport.intersects((shape[1] - position.lon) * eastScale,
                                    (shape[0] - position.lat) * METERS_PER_MICRODEGREE,
                                    (shape[end + 1] - position.lon) * eastScale,
                                    (shape[end] - position.lat) * METERS_PER_MICRODEGREE)
                            && !roadTypes.isPrivateOrParking(owner, branch.key, now)) {
                        visible.add(shape);
                    }
                }
            }
        }
        if (owner != null && pending.size() < MAX_PENDING && !candidates.isEmpty() && now >= nextQuery) {
            candidates.sort(java.util.Comparator
                    .comparing((Junction junction) -> !viewport.contains(
                            (junction.center.lon - position.lon) * eastScale,
                            (junction.center.lat - position.lat) * METERS_PER_MICRODEGREE))
                    .thenComparing(results::containsKey));
            nextQuery = now + 1_000;
            int slots = Math.min(MAX_PENDING - pending.size(), candidates.size());
            for (int i = 0; i < slots; i++) {
                if (!query(owner, candidates.get(i), now)) {
                    break;
                }
            }
        }
        return visible;
    }

    private static List<Junction> junctions(int[] points) {
        if (points == null) {
            return List.of();
        }
        var path = new ArrayList<Coord>();
        for (int i = 0; i + 1 < points.length; i += 2) {
            var point = new Coord(points[i], points[i + 1]);
            if (path.isEmpty() || !path.get(path.size() - 1).equals(point)) {
                path.add(point);
            }
        }
        var junctions = new ArrayList<Junction>();
        for (int i = 1; i + 1 < path.size(); i++) {
            junctions.add(new Junction(path.get(i - 1), path.get(i), path.get(i + 1)));
        }
        return junctions;
    }

    private boolean query(Activity owner, Junction junction, long now) {
        Coord center = junction.center;
        var probes = new ArrayList<Coord>();
        probes.add(center.interpolate(junction.before, Math.min(0.5, 12 / center.distance(junction.before))));
        probes.add(center.interpolate(junction.after, Math.min(0.5, 12 / center.distance(junction.after))));
        for (int i = 0; i < SAMPLES; i++) {
            double angle = 2 * Math.PI * i / SAMPLES;
            probes.add(new Coord(center.lat + (int) Math.round(14 * Math.cos(angle) / METERS_PER_MICRODEGREE),
                    center.lon + (int) Math.round(14 * Math.sin(angle) / Math.max(0.001, center.eastScale()))));
        }
        var batch = new Batch(junction, now + 3_000);
        pending.put(junction, batch);
        try {
            if (nearest == null) {
                nearest = Class.forName("com.waze.map.Moto2RoadProbeBridge")
                        .getMethod("nearest", Activity.class, int.class, int.class, Consumer.class);
            }
            for (int i = 0; i < probes.size(); i++) {
                int index = i;
                Coord probe = probes.get(i);
                Consumer<Object> callback = value -> main.post(() -> receive(batch, index, probe, value, now));
                nearest.invoke(null, owner, probe.lat, probe.lon, callback);
            }
        } catch (ReflectiveOperationException | LinkageError error) {
            pending.remove(junction);
            nextQuery = now + RETRY_MS;
            Log.w("Moto2Branches", "Native road lookup unavailable", error);
            return false;
        }
        return true;
    }

    private void receive(Batch batch, int index, Coord probe, Object value, long now) {
        if (pending.get(batch.junction) != batch) {
            return;
        }
        Road road = readRoad(value);
        double tolerance = index < 2 ? 3 : 10;
        if (road != null && distanceToShape(probe, road.shape) <= tolerance) {
            batch.lines[index] = road;
        }
        if (--batch.remaining == 0) {
            pending.remove(batch.junction);
            List<Branch> branches = branches(batch);
            results.put(batch.junction, new Result(branches,
                    branches.isEmpty() ? now + RETRY_MS : Long.MAX_VALUE));
        }
    }

    private static List<Branch> branches(Batch batch) {
        Road before = batch.lines[0];
        Road after = batch.lines[1];
        if (before == null || after == null || before.key == after.key) {
            return List.of();
        }
        Coord junction = batch.junction.center;
        Coord node = endpointNear(before, junction);
        if (node == null || !node.equals(endpointNear(after, junction))) {
            return List.of();
        }
        var found = new LinkedHashMap<Long, Branch>();
        for (int i = 2; i < batch.lines.length; i++) {
            Road candidate = batch.lines[i];
            if (candidate == null || candidate.key == before.key || candidate.key == after.key
                    || found.containsKey(candidate.key) || !node.equals(endpointNear(candidate, junction))) {
                continue;
            }
            int[] shape = stub(candidate, node);
            if (shape.length >= 4) {
                found.put(candidate.key, new Branch(candidate.key, shape));
            }
        }
        return List.copyOf(found.values());
    }

    private static Coord endpointNear(Road road, Coord junction) {
        Coord first = road.shape.get(0);
        Coord last = road.shape.get(road.shape.size() - 1);
        if (first.distance(junction) <= 2) {
            return first;
        }
        return last.distance(junction) <= 2 ? last : null;
    }

    private static int[] stub(Road road, Coord node) {
        int[] points = new int[road.shape.size() * 2];
        points[0] = node.lat;
        points[1] = node.lon;
        int size = 2;
        int direction = node.equals(road.shape.get(0)) ? 1 : -1;
        int start = direction == 1 ? 1 : road.shape.size() - 2;
        double remaining = 35;
        Coord previous = node;
        for (int i = start; i >= 0 && i < road.shape.size() && remaining > 0; i += direction) {
            Coord next = road.shape.get(i);
            double distance = previous.distance(next);
            if (distance > 0) {
                Coord end = previous.interpolate(next, Math.min(1, remaining / distance));
                points[size++] = end.lat;
                points[size++] = end.lon;
                remaining -= distance;
            }
            previous = next;
        }
        return Arrays.copyOf(points, size);
    }

    private static double distanceToShape(Coord probe, List<Coord> shape) {
        double nearest = Double.POSITIVE_INFINITY;
        Coord previous = shape.get(0);
        for (int i = 1; i < shape.size(); i++) {
            Coord next = shape.get(i);
            double x = (previous.lon - probe.lon) * probe.eastScale();
            double y = (previous.lat - probe.lat) * METERS_PER_MICRODEGREE;
            double dx = (next.lon - previous.lon) * probe.eastScale();
            double dy = (next.lat - previous.lat) * METERS_PER_MICRODEGREE;
            double length = dx * dx + dy * dy;
            double fraction = length == 0 ? 0 : Math.max(0, Math.min(1, -(x * dx + y * dy) / length));
            nearest = Math.min(nearest, Math.hypot(x + fraction * dx, y + fraction * dy));
            previous = next;
        }
        return nearest;
    }

    private static Road readRoad(Object value) {
        if (value == null) {
            return null;
        }
        try {
            Class<?> type = value.getClass();
            int tile = (int) type.getMethod("getTileId").invoke(value);
            int line = (int) type.getMethod("getLineId").invoke(value);
            List<?> positions = (List<?>) type.getMethod("getPositionsList").invoke(value);
            if (positions.size() < 2) {
                return null;
            }
            Class<?> positionType = positions.get(0).getClass();
            Method latitude = positionType.getMethod("getLatitude");
            Method longitude = positionType.getMethod("getLongitude");
            var shape = new ArrayList<Coord>(positions.size());
            for (Object point : positions) {
                shape.add(new Coord((int) latitude.invoke(point), (int) longitude.invoke(point)));
            }
            return new Road(((long) tile << 32) | Integer.toUnsignedLong(line), shape);
        } catch (ReflectiveOperationException error) {
            Log.w("Moto2Branches", "Could not read Waze road geometry", error);
            return null;
        }
    }
}
