import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;

/** Builds one minimap frame from Waze coordinates in millionths of a degree. */
public final class Moto2Route {
    private static final double METERS_PER_DEGREE = 111_195;
    private static final int REPORT_ALERT_DISTANCE_METERS = 300;
    private static final double BRANCH_HALF_WIDTH_METERS = 4;
    private static final double BRANCH_DRAW_LENGTH_METERS = 40;
    private static final double BRANCH_MIN_ANGLE = Math.toRadians(30);
    private static final double BRANCH_JUNCTION_TOLERANCE_METERS = 0.25;
    private static final double GPS_MATCH_MARGIN_METERS = 10;
    private static final double OFF_ROUTE_DISTANCE_METERS = 10;
    private static final double MAX_ROUTE_DISTANCE_ERROR_METERS = 100;
    private static final int MAX_POINTS = 32;
    private static final int FINISH = -55;
    private static final int TURN = -54;
    private static final int OFF_ROUTE_TARGET = -53;
    private static final int SAD_FACE = -51; // Native sad face, encoded as CD FF ... 01.
    private static final int CAMERA = -48;
    private static final int FIRST_STOP = 0x65;

    public static final class Markers {
        private final List<Marker> locations = new ArrayList<>();
        private final List<Maneuver> turns = new ArrayList<>();
        private final List<TurnAnchor> turnAnchors = new ArrayList<>();
        private long segmentMeters;
        private int firstWaypointMeters = -1;

        public void addWaypointDistance(int meters) {
            if (firstWaypointMeters < 0 && meters >= 0) {
                firstWaypointMeters = meters;
            }
        }

        int firstWaypointMeters() {
            return firstWaypointMeters;
        }

        public void addSegment(int lengthMeters, String instruction, int exit) {
            if (lengthMeters > 0) {
                segmentMeters += lengthMeters;
                if (isManeuver(instruction)) {
                    turns.add(new Maneuver(segmentMeters, instruction, exit));
                }
            }
        }

        Maneuver nextManeuver(long traveledMeters) {
            for (Maneuver turn : turns) {
                if (turn.offsetMeters() >= traveledMeters) {
                    return turn;
                }
            }
            return null;
        }

        public void addCamera(int latitude, int longitude) {
            locations.add(new Marker(CAMERA, latitude, longitude));
        }

        long cameraCount() {
            return locations.stream().filter(marker -> marker.type == CAMERA).count();
        }

        void writeRenderInputs(org.json.JSONStringer json) throws org.json.JSONException {
            json.object().key("locations").array();
            for (Marker marker : locations) {
                json.object().key("type").value(marker.type).key("latitude").value(marker.latitude)
                        .key("longitude").value(marker.longitude).endObject();
            }
            json.endArray().key("turnAnchors").array();
            for (TurnAnchor anchor : turnAnchors) {
                json.object().key("fraction").value(anchor.fraction).key("latitude").value(anchor.latitude)
                        .key("longitude").value(anchor.longitude).endObject();
            }
            json.endArray().endObject();
        }

        public void addStop(int latitude, int longitude) {
            locations.add(new Marker(FIRST_STOP, latitude, longitude));
        }

        void locateTurns(int[] route) {
            if (route.length < 4 || turns.isEmpty()) {
                return;
            }
            double[] offsets = new double[route.length / 2];
            for (int i = 1; i < offsets.length; i++) {
                int index = i * 2;
                double latitude = route[index - 2] / 1e6;
                double longitude = route[index - 1] / 1e6;
                double middleLatitude = (latitude + route[index] / 1e6) / 2;
                double eastScale = METERS_PER_DEGREE * Math.cos(Math.toRadians(middleLatitude));
                Point delta = project(route[index], route[index + 1], latitude, longitude, eastScale);
                offsets[i] = offsets[i - 1] + Math.hypot(delta.x, delta.y);
            }

            double total = offsets[offsets.length - 1];
            int next = 1;
            for (Maneuver turn : turns) {
                double fraction = (double) turn.offsetMeters() / segmentMeters;
                double target = total * fraction;
                if (target >= total) {
                    break;
                }
                while (offsets[next] <= target) {
                    next++;
                }
                double ratio = (target - offsets[next - 1]) / (offsets[next] - offsets[next - 1]);
                int index = next * 2;
                int latitude = (int) Math.round(route[index - 2] + ratio * (route[index] - route[index - 2]));
                int startLongitude = route[index - 1];
                double delta = Math.IEEEremainder(route[index + 1] - (double) startLongitude, 360e6);
                int longitude = (int) Math.round(Math.IEEEremainder(startLongitude + ratio * delta, 360e6));
                turnAnchors.add(new TurnAnchor(fraction, latitude, longitude));
            }
        }
    }

    record Maneuver(long offsetMeters, String instruction, int exit) {}
    private record Marker(int type, int latitude, int longitude) {}
    private record TurnAnchor(double fraction, int latitude, int longitude) {}
    public record Camera(int latitude, int longitude) {}
    public record RouteReport(int id, int latitude, int longitude, boolean personalSafety) {
        public RouteReport(int id, int latitude, int longitude) {
            this(id, latitude, longitude, false);
        }
    }

    static boolean sameCamera(Camera first, Camera second) {
        double latitude = first.latitude / 1e6;
        double eastScale = METERS_PER_DEGREE * Math.cos(Math.toRadians(latitude));
        Point delta = project(second.latitude, second.longitude, latitude, first.longitude / 1e6, eastScale);
        return Math.hypot(delta.x, delta.y) <= 15;
    }

    static boolean isRadarIcon(String resource) {
        int end = resource.length();
        for (char suffix : new char[]{'@', '.'}) {
            int index = resource.indexOf(suffix, resource.lastIndexOf('/') + 1);
            if (index >= 0) {
                end = Math.min(end, index);
            }
        }
        return switch (resource.substring(resource.lastIndexOf('/') + 1, end)) {
            case "map_insights_camera_speed", "bigpin_speed_camera", "bigpin_red_light_speed_camera",
                    "bigpin_red_light_and_speed_camera", "icon_report_camera_speed", "icon_alerter_cam_speed" -> true;
            default -> false;
        };
    }

    private static boolean isManeuver(String instruction) {
        return switch (instruction) {
            case "TURN_LEFT", "TURN_RIGHT", "KEEP_LEFT", "KEEP_RIGHT", "EXIT_LEFT", "EXIT_RIGHT",
                    "SLIGHT_LEFT", "SLIGHT_RIGHT", "SHARP_LEFT", "SHARP_RIGHT", "U_TURN",
                    "ROUNDABOUT_ENTER", "ROUNDABOUT_EXIT", "ROUNDABOUT_LEFT", "ROUNDABOUT_RIGHT",
                    "ROUNDABOUT_STRAIGHT", "ROUNDABOUT_U", "ROUNDABOUT_EXIT_LEFT", "ROUNDABOUT_EXIT_RIGHT",
                    "ROUNDABOUT_EXIT_STRAIGHT", "ROUNDABOUT_EXIT_U" -> true;
            default -> false;
        };
    }

    private record Point(double x, double y) {
        double distanceTo(Point other) {
            return Math.hypot(x - other.x, y - other.y);
        }

        Point interpolate(Point other, double fraction) {
            return new Point(x + (other.x - x) * fraction, y + (other.y - y) * fraction);
        }
    }

    // Beeline's a82 profiles are selected by GPS speed before clipping in screen space.
    private record MapProfile(double verticalScale, double verticalOffset,
            double perspective, double depthOffset, double radius) {
        private static final MapProfile STOPPED = new MapProfile(1, 0, 0, 0.7282, 412);
        private static final MapProfile SLOW = new MapProfile(0.8137, -40.3883, 0.0010, 0.7767, 309);
        private static final MapProfile MEDIUM = new MapProfile(0.6988, -49.2233, 0.0013, 0.9466, 280);
        private static final MapProfile FAST = new MapProfile(0.6332, -64.3689, 0.0014, 1.2379, 250);
    }

    private record MapPoint(double x, double y, double depth) {
        Point screen() {
            return new Point(x / depth, y / depth);
        }
    }

    static final class MapViewport {
        private static final double MIN_DEPTH = 0.1;
        private static final double MAX_SEGMENT_PIXELS = 51;
        private static final Point SCREEN_CENTER = new Point(0, 0);
        private final MapProfile profile;
        private final double sin;
        private final double cos;

        MapViewport(int heading, long speedCmPerSecond) {
            profile = speedCmPerSecond >= 1861 ? MapProfile.FAST
                    : speedCmPerSecond >= 750 ? MapProfile.MEDIUM
                    : speedCmPerSecond >= 194 ? MapProfile.SLOW : MapProfile.STOPPED;
            sin = Math.sin(Math.toRadians(heading));
            cos = Math.cos(Math.toRadians(heading));
        }

        private MapPoint project(Point point) {
            double right = point.x * cos - point.y * sin;
            double forward = point.x * sin + point.y * cos;
            return new MapPoint(right, forward * profile.verticalScale + profile.verticalOffset,
                    forward * profile.perspective + profile.depthOffset);
        }

        boolean contains(double east, double north) {
            MapPoint projected = project(new Point(east, north));
            return projected.depth >= MIN_DEPTH && projected.screen().distanceTo(SCREEN_CENTER) < profile.radius;
        }

        private record Segment(Point start, Point end, MapPoint projectedStart, MapPoint projectedEnd) {
            // Perspective divides by depth, so screen fractions need converting back to ground fractions.
            Point groundAt(double screenFraction) {
                double startWeight = (1 - screenFraction) * projectedEnd.depth;
                double endWeight = screenFraction * projectedStart.depth;
                return start.interpolate(end, endWeight / (startWeight + endWeight));
            }
        }

        private enum ClipResult { OUTSIDE, EXITS, ENDS_INSIDE }

        boolean intersects(double east, double north, double otherEast, double otherNorth) {
            return clip(new Point(east, north), new Point(otherEast, otherNorth), null, false)
                    != ClipResult.OUTSIDE;
        }

        private ClipResult clip(Point start, Point end, List<Point> run, boolean subdivide) {
            MapPoint startProjection = project(start);
            MapPoint endProjection = project(end);
            if (startProjection.depth < MIN_DEPTH && endProjection.depth < MIN_DEPTH) {
                return ClipResult.OUTSIDE;
            }
            boolean endsBeforeHorizon = endProjection.depth < MIN_DEPTH;
            if (startProjection.depth < MIN_DEPTH) {
                start = start.interpolate(end, (MIN_DEPTH - startProjection.depth)
                        / (endProjection.depth - startProjection.depth));
                startProjection = project(start);
            } else if (endsBeforeHorizon) {
                end = start.interpolate(end, (MIN_DEPTH - startProjection.depth)
                        / (endProjection.depth - startProjection.depth));
                endProjection = project(end);
            }

            Point screenStart = startProjection.screen();
            Point screenEnd = endProjection.screen();
            double dx = screenEnd.x - screenStart.x;
            double dy = screenEnd.y - screenStart.y;
            double lengthSquared = dx * dx + dy * dy;
            if (lengthSquared == 0) {
                return ClipResult.OUTSIDE;
            }
            double center = -(screenStart.x * dx + screenStart.y * dy) / lengthSquared;
            double cross = screenStart.x * dy - screenStart.y * dx;
            double margin = profile.radius * profile.radius - cross * cross / lengthSquared;
            if (margin <= 0) {
                return ClipResult.OUTSIDE;
            }
            double halfWidth = Math.sqrt(margin / lengthSquared);
            double from = Math.max(0, center - halfWidth);
            double to = Math.min(1, center + halfWidth);
            if (from >= to) {
                return ClipResult.OUTSIDE;
            }
            if (run != null) {
                var segment = new Segment(start, end, startProjection, endProjection);
                if (run.isEmpty()) {
                    run.add(segment.groundAt(from));
                }
                // The official app subdivides long segments in projected space before encoding meters.
                int parts = 1;
                double pixels = Math.sqrt(lengthSquared) * (to - from);
                while (subdivide && pixels / parts > MAX_SEGMENT_PIXELS) {
                    parts *= 2;
                }
                for (int i = 1; i <= parts; i++) {
                    run.add(segment.groundAt(from + (to - from) * i / parts));
                }
            }
            return to == 1 && !endsBeforeHorizon ? ClipResult.ENDS_INSIDE : ClipResult.EXITS;
        }
    }

    record Prediction(Point[] points, int segment, Point start, double latitude,
            double longitude, double eastScale) {
        Moto2MinimapPosition.Position advance(double meters, boolean moving) {
            Point position = start;
            double heading = 0;
            for (int i = segment + 1; i < points.length; i++) {
                Point end = points[i];
                double length = position.distanceTo(end);
                if (length == 0) {
                    continue;
                }
                heading = Math.toDegrees(Math.atan2(end.x - position.x, end.y - position.y));
                if (meters < length) {
                    position = position.interpolate(end, meters / length);
                    return toPosition(position, heading, moving);
                }
                meters -= length;
                position = end;
            }
            return toPosition(position, heading, false);
        }

        private Moto2MinimapPosition.Position toPosition(Point point, double heading, boolean moving) {
            return new Moto2MinimapPosition.Position(latitude + point.y / METERS_PER_DEGREE,
                    Math.IEEEremainder(longitude + point.x / eastScale, 360), (float) heading, moving);
        }
    }

    static Prediction prediction(int[] route, double latitude, double longitude, float bearing) {
        double eastScale = METERS_PER_DEGREE * Math.cos(Math.toRadians(latitude));
        if (route == null || route.length < 4 || eastScale < 1) {
            return null;
        }
        Point[] points = new Point[route.length / 2];
        for (int i = 0; i < points.length; i++) {
            points[i] = project(route[2 * i], route[2 * i + 1], latitude, longitude, eastScale);
        }
        int bestSegment = -1;
        Point best = null;
        double nearest = 10;
        double bestOffset = 0;
        double offset = 0;
        double firstMatch = Double.NaN;
        double lastMatch = Double.NaN;
        for (int i = 0; i < points.length - 1; i++) {
            Point start = points[i];
            Point end = points[i + 1];
            double length = start.distanceTo(end);
            if (length == 0) {
                continue;
            }
            double dx = end.x - start.x;
            double dy = end.y - start.y;
            double heading = Math.toDegrees(Math.atan2(dx, dy));
            Point candidate = nearestPoint(start, end);
            double distance = Math.hypot(candidate.x, candidate.y);
            if (distance < 10 && Math.abs(Math.IEEEremainder(heading - bearing, 360)) <= 45) {
                lastMatch = offset + start.distanceTo(candidate);
                if (Double.isNaN(firstMatch)) {
                    firstMatch = lastMatch;
                }
                if (distance < nearest) {
                    nearest = distance;
                    best = candidate;
                    bestSegment = i;
                    bestOffset = lastMatch;
                }
            }
            offset += length;
        }
        if (bestSegment < 0 || bestOffset - firstMatch > 20 || lastMatch - bestOffset > 20) {
            return null;
        }
        return new Prediction(points, bestSegment, best, latitude, longitude, eastScale);
    }

    static double progressOffset(int[] route, double latitude, double longitude) {
        if (route == null || route.length < 4) {
            return Double.NaN;
        }
        double eastScale = METERS_PER_DEGREE * Math.cos(Math.toRadians(latitude));
        Point start = project(route[0], route[1], latitude, longitude, eastScale);
        double offset = 0;
        double bestDistance = 20;
        double bestOffset = Double.NaN;
        double firstOffset = Double.POSITIVE_INFINITY;
        double lastOffset = Double.NEGATIVE_INFINITY;
        for (int i = 2; i < route.length; i += 2) {
            Point end = project(route[i], route[i + 1], latitude, longitude, eastScale);
            Point candidate = nearestPoint(start, end);
            double distance = Math.hypot(candidate.x, candidate.y);
            if (distance <= 20) {
                double candidateOffset = offset + start.distanceTo(candidate);
                firstOffset = Math.min(firstOffset, candidateOffset);
                lastOffset = Math.max(lastOffset, candidateOffset);
                if (distance <= bestDistance) {
                    bestDistance = distance;
                    bestOffset = candidateOffset;
                }
            }
            offset += start.distanceTo(end);
            start = end;
        }
        // Two nearby pieces of road may be far apart along the route.
        return lastOffset - firstOffset > 45 ? Double.NaN : bestOffset;
    }

    private static Point nearestPoint(Point start, Point end) {
        return nearestPoint(start, end, 0, 0);
    }

    private static Point nearestPoint(Point start, Point end, double x, double y) {
        double dx = end.x - start.x;
        double dy = end.y - start.y;
        double squaredLength = dx * dx + dy * dy;
        double fraction = squaredLength == 0 ? 0
                : Math.max(0, Math.min(1, ((x - start.x) * dx + (y - start.y) * dy) / squaredLength));
        return start.interpolate(end, fraction);
    }

    private static double branchHeading(Point[] route, Point start, Point end) {
        double heading = Math.atan2(end.y - start.y, end.x - start.x);
        double nearest = Double.POSITIVE_INFINITY;
        for (int i = 1; i < route.length; i++) {
            Point junction = nearestPoint(route[i - 1], route[i], start.x, start.y);
            nearest = Math.min(nearest, start.distanceTo(junction));
        }
        var routeHeadings = new ArrayList<Double>();
        for (int i = 1; i < route.length; i++) {
            Point from = route[i - 1];
            Point to = route[i];
            Point junction = nearestPoint(from, to, start.x, start.y);
            if (start.distanceTo(junction) > nearest + BRANCH_JUNCTION_TOLERANCE_METERS) {
                continue;
            }
            // At a vertex, use the directions that actually leave the junction.
            if (junction.distanceTo(from) > BRANCH_JUNCTION_TOLERANCE_METERS) {
                routeHeadings.add(Math.atan2(from.y - junction.y, from.x - junction.x));
            }
            if (junction.distanceTo(to) > BRANCH_JUNCTION_TOLERANCE_METERS) {
                routeHeadings.add(Math.atan2(to.y - junction.y, to.x - junction.x));
            }
        }
        if (branchAngleIsClear(heading, routeHeadings)) {
            return heading;
        }
        double best = heading;
        double smallestRotation = Double.POSITIVE_INFINITY;
        for (double routeHeading : routeHeadings) {
            for (double candidate : new double[]{routeHeading - BRANCH_MIN_ANGLE, routeHeading + BRANCH_MIN_ANGLE}) {
                double rotation = Math.abs(Math.IEEEremainder(candidate - heading, 2 * Math.PI));
                if (rotation < smallestRotation && branchAngleIsClear(candidate, routeHeadings)) {
                    best = candidate;
                    smallestRotation = rotation;
                }
            }
        }
        return best;
    }

    private static boolean branchAngleIsClear(double heading, List<Double> routeHeadings) {
        for (double routeHeading : routeHeadings) {
            if (Math.abs(Math.IEEEremainder(heading - routeHeading, 2 * Math.PI)) < BRANCH_MIN_ANGLE - 1e-9) {
                return false;
            }
        }
        return true;
    }

    static List<byte[]> frame(int[] route, double latitude, double longitude, float bearing, boolean moving) {
        return frame(route, null, latitude, longitude, bearing, moving);
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, boolean moving) {
        return frame(route, markers, latitude, longitude, bearing, moving, List.of(), null);
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, boolean moving, List<Camera> camerasOnRoute, Camera cameraAlert) {
        return frame(route, markers, latitude, longitude, bearing, moving, camerasOnRoute, cameraAlert, -1);
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, boolean moving, List<Camera> camerasOnRoute, Camera cameraAlert,
            int distanceRemainingMeters) {
        return frame(route, markers, latitude, longitude, bearing, moving, camerasOnRoute,
                cameraAlert, distanceRemainingMeters, null);
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, boolean moving, List<Camera> camerasOnRoute, Camera cameraAlert,
            int distanceRemainingMeters, java.util.function.Consumer<Camera> radarAhead) {
        return frame(route, markers, latitude, longitude, bearing, moving, camerasOnRoute,
                cameraAlert, distanceRemainingMeters, radarAhead, List.of());
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, boolean moving, List<Camera> camerasOnRoute, Camera cameraAlert,
            int distanceRemainingMeters, java.util.function.Consumer<Camera> radarAhead,
            List<int[]> branches) {
        return frame(route, markers, latitude, longitude, bearing, moving, camerasOnRoute,
                cameraAlert, distanceRemainingMeters, radarAhead, branches, List.of(), null);
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, boolean moving, List<Camera> camerasOnRoute, Camera cameraAlert,
            int distanceRemainingMeters, java.util.function.Consumer<Camera> radarAhead,
            List<int[]> branches, List<RouteReport> reportsOnRoute,
            java.util.function.ObjIntConsumer<RouteReport> reportAhead) {
        long speed = moving ? 556L : 0L;
        return frame(route, markers, latitude, longitude, bearing, speed,
                camerasOnRoute, cameraAlert, distanceRemainingMeters, radarAhead, branches, reportsOnRoute,
                reportAhead, new MapViewport(Math.floorMod(Math.round(bearing), 360), speed));
    }

    static List<byte[]> frame(int[] route, Markers markers, double latitude, double longitude,
            float bearing, long speedCmPerSecond, List<Camera> camerasOnRoute, Camera cameraAlert,
            int distanceRemainingMeters, java.util.function.Consumer<Camera> radarAhead,
            List<int[]> branches, List<RouteReport> reportsOnRoute,
            java.util.function.ObjIntConsumer<RouteReport> reportAhead, MapViewport viewport) {
        var packets = new ArrayList<byte[]>();
        int heading = Math.floorMod(Math.round(bearing), 360);
        packets.add(new byte[]{0x12, (byte) (heading >>> 8), (byte) heading, 0x00, 0x01,
                (byte) (speedCmPerSecond >>> 24), (byte) (speedCmPerSecond >>> 16),
                (byte) (speedCmPerSecond >>> 8), (byte) speedCmPerSecond});
        packets.add(new byte[]{0x1f, 0x00, 0x18, 0x0a});
        if (route != null && route.length >= 4) {
            double eastScale = METERS_PER_DEGREE * Math.cos(Math.toRadians(latitude));
            Point[] points = new Point[route.length / 2];
            double[] offsets = new double[points.length];
            for (int i = 0; i < points.length; i++) {
                points[i] = project(route[2 * i], route[2 * i + 1], latitude, longitude, eastScale);
                if (i > 0) {
                    offsets[i] = offsets[i - 1] + points[i - 1].distanceTo(points[i]);
                }
            }
            double nearest = Double.POSITIVE_INFINITY;
            Point split = points[0];
            int segment = 0;
            Point[] projections = distanceRemainingMeters >= 0 ? new Point[points.length - 1] : null;
            for (int i = 0; i < points.length - 1; i++) {
                Point start = points[i];
                Point end = points[i + 1];
                Point candidate = nearestPoint(start, end);
                if (projections != null) {
                    projections[i] = candidate;
                }
                double distance = Math.hypot(candidate.x, candidate.y);
                if (distance < nearest) {
                    nearest = distance;
                    split = candidate;
                    segment = i;
                }
            }
            double routeLength = offsets[offsets.length - 1];
            if (projections != null) {
                double bestError = MAX_ROUTE_DISTANCE_ERROR_METERS;
                double maxDistance = nearest + GPS_MATCH_MARGIN_METERS;
                for (int i = 0; i < projections.length; i++) {
                    Point candidate = projections[i];
                    double remaining = routeLength - offsets[i] - points[i].distanceTo(candidate);
                    double error = Math.abs(remaining - distanceRemainingMeters);
                    if (error < bestError && Math.hypot(candidate.x, candidate.y) <= maxDistance) {
                        bestError = error;
                        split = candidate;
                        segment = i;
                    }
                }
                nearest = Math.hypot(split.x, split.y);
            }
            for (int[] branch : branches) {
                // The Moto II can display intermediate branch vertices as white dots.
                Point start = project(branch[0], branch[1], latitude, longitude, eastScale);
                int endIndex = branch.length - 2;
                Point end = project(branch[endIndex], branch[endIndex + 1],
                        latitude, longitude, eastScale);
                double length = start.distanceTo(end);
                if (length == 0) {
                    continue;
                }
                double branchHeading = branchHeading(points, start, end);
                double directionX = Math.cos(branchHeading);
                double directionY = Math.sin(branchHeading);
                end = new Point(start.x + directionX * BRANCH_DRAW_LENGTH_METERS,
                        start.y + directionY * BRANCH_DRAW_LENGTH_METERS);
                double offsetX = -directionY * BRANCH_HALF_WIDTH_METERS;
                double offsetY = directionX * BRANCH_HALF_WIDTH_METERS;
                Point leftStart = new Point(start.x + offsetX, start.y + offsetY);
                Point rightStart = new Point(start.x - offsetX, start.y - offsetY);
                Point leftEnd = new Point(end.x + offsetX, end.y + offsetY);
                Point rightEnd = new Point(end.x - offsetX, end.y - offsetY);
                addClippedLines(packets, 3, new Point[] {leftStart, leftEnd}, leftStart, 1, 1, viewport);
                addClippedLines(packets, 3, new Point[] {rightStart, rightEnd}, rightStart, 1, 1, viewport);
            }
            // Draw the traveled line first so the remaining route can cover it where they overlap.
            addClippedLines(packets, 2, points, split, segment, -1, viewport);
            addClippedLines(packets, 1, points, split, segment + 1, 1, viewport);
            if (nearest > OFF_ROUTE_DISTANCE_METERS) {
                // The Moto II draws the dotted connector to this single target.
                var connector = new ArrayList<Point>();
                viewport.clip(MapViewport.SCREEN_CENTER, split, connector, false);
                if (!connector.isEmpty()) {
                    addPointRecord(packets, OFF_ROUTE_TARGET, connector.get(connector.size() - 1));
                }
            }
            double progress = offsets[segment] + points[segment].distanceTo(split);
            for (RouteReport report : reportsOnRoute) {
                Point position = project(report.latitude, report.longitude, latitude, longitude, eastScale);
                if (report.personalSafety) {
                    addMarker(packets, FINISH, position, viewport);
                }
                addMarker(packets, SAD_FACE, position, viewport);
            }
            if (reportAhead != null && nearest <= 50) {
                for (RouteReport report : reportsOnRoute) {
                    Point position = project(report.latitude, report.longitude, latitude, longitude, eastScale);
                    if (Math.hypot(position.x, position.y) <= 330) {
                        double ahead = routeOffset(points, offsets, position) - progress;
                        if (ahead > 0 && ahead <= REPORT_ALERT_DISTANCE_METERS) {
                            reportAhead.accept(report, (int) Math.round(ahead));
                        }
                    }
                }
            }
            var radarCandidates = new ArrayList<>(camerasOnRoute);
            if (cameraAlert != null) {
                radarCandidates.add(cameraAlert);
            }
            if (markers != null) {
                addTurnMarkers(packets, markers, routeLength, progress, latitude, longitude, eastScale, viewport);
            }
            var cameraPoints = new ArrayList<Point>();
            for (Camera camera : radarCandidates) {
                addCamera(packets, cameraPoints,
                        project(camera.latitude, camera.longitude, latitude, longitude, eastScale), viewport);
            }
            if (radarAhead != null && nearest <= 50) {
                if (markers != null) {
                    for (Marker marker : markers.locations) {
                        if (marker.type == CAMERA) {
                            radarCandidates.add(new Camera(marker.latitude, marker.longitude));
                        }
                    }
                }
                for (Camera camera : radarCandidates) {
                    Point position = project(camera.latitude, camera.longitude, latitude, longitude, eastScale);
                    if (Math.hypot(position.x, position.y) > 150) {
                        continue;
                    }
                    double ahead = routeOffset(points, offsets, position) - progress;
                    if (ahead > 0 && ahead <= 150) {
                        radarAhead.accept(camera);
                    }
                }
            }
            if (markers != null) {
                addMapIcons(packets, markers, points[points.length - 1],
                        latitude, longitude, eastScale, cameraPoints, viewport);
            }
        }
        packets.add(new byte[]{0x1f, 0x20, 0x08, 0x01});
        return packets;
    }

    private static double routeOffset(Point[] route, double[] offsets, Point position) {
        double closest = 30;
        double offset = Double.NaN;
        for (int i = 1; i < route.length; i++) {
            Point start = route[i - 1];
            Point end = route[i];
            double dx = end.x - start.x;
            double dy = end.y - start.y;
            double lengthSquared = dx * dx + dy * dy;
            if (lengthSquared == 0) {
                continue;
            }
            double fraction = ((position.x - start.x) * dx + (position.y - start.y) * dy) / lengthSquared;
            double clamped = Math.max(0, Math.min(1, fraction));
            double distance = position.distanceTo(start.interpolate(end, clamped));
            if (distance < closest) {
                closest = distance;
                offset = offsets[i - 1] + clamped * Math.sqrt(lengthSquared);
            }
        }
        return offset;
    }

    private static Point project(int lat, int lon, double latitude, double longitude, double eastScale) {
        double east = Math.IEEEremainder(lon / 1e6 - longitude, 360);
        return new Point(east * eastScale, (lat / 1e6 - latitude) * METERS_PER_DEGREE);
    }

    private static void addTurnMarkers(List<byte[]> packets, Markers markers, double routeLength,
            double progress, double latitude, double longitude, double eastScale, MapViewport viewport) {
        for (TurnAnchor anchor : markers.turnAnchors) {
            double distanceAhead = anchor.fraction * routeLength - progress;
            if (distanceAhead >= 0) {
                addMarker(packets, TURN, project(anchor.latitude, anchor.longitude, latitude, longitude, eastScale),
                        viewport);
            }
        }
    }

    private static void addMapIcons(List<byte[]> packets, Markers markers, Point finish,
            double latitude, double longitude, double eastScale, List<Point> cameraPoints, MapViewport viewport) {
        int stopType = FIRST_STOP;
        for (Marker marker : markers.locations) {
            Point position = project(marker.latitude, marker.longitude, latitude, longitude, eastScale);
            if (marker.type == CAMERA) {
                addCamera(packets, cameraPoints, position, viewport);
            } else if (position.distanceTo(finish) > 10 && stopType < FIRST_STOP + 9) {
                addMarker(packets, stopType++, position, viewport);
            }
        }

        addMarker(packets, FINISH, finish, viewport);
    }

    private static void addCamera(List<byte[]> packets, List<Point> shown, Point position, MapViewport viewport) {
        if (!viewport.contains(position.x, position.y)) {
            return;
        }
        for (Point camera : shown) {
            if (camera.distanceTo(position) <= 15) {
                return;
            }
        }
        shown.add(position);
        addMarker(packets, CAMERA, position, viewport);
    }

    private static void addMarker(List<byte[]> packets, int type, Point position, MapViewport viewport) {
        if (viewport.contains(position.x, position.y)) {
            addPointRecord(packets, type, position);
        }
    }

    private static void addPointRecord(List<byte[]> packets, int type, Point position) {
        var data = new ByteArrayOutputStream();
        writeDelta(data, (int) Math.round(position.x));
        writeDelta(data, (int) Math.round(position.y));
        addRecord(packets, type, data);
    }

    static boolean isCameraRecord(byte[] packet) {
        return packet.length >= 14 && packet[0] == 0x1f && packet[1] == 0x10
                && packet[2] == 0x08 && (packet[3] & 0xff) == 0xd0;
    }

    private static void addClippedLines(List<byte[]> packets, int type, Point[] points, Point split,
            int index, int direction, MapViewport viewport) {
        var run = new ArrayList<Point>();
        Point previous = split;
        for (int i = index; i >= 0 && i < points.length; i += direction) {
            Point point = points[i];
            if (point.equals(previous)) {
                continue;
            }
            if (viewport.clip(previous, point, run, type != 3) != MapViewport.ClipResult.ENDS_INSIDE
                    && !run.isEmpty()) {
                addLine(packets, type, run);
                run.clear();
            }
            previous = point;
        }
        addLine(packets, type, run);
    }

    private static void addLine(List<byte[]> packets, int type, List<Point> run) {
        if (run.size() < 2) {
            return;
        }
        var data = new ByteArrayOutputStream();
        int x = (int) Math.round(run.get(0).x);
        int y = (int) Math.round(run.get(0).y);
        writeDelta(data, x);
        writeDelta(data, y);
        int count = 1;
        for (int i = 1; i < run.size(); i++) {
            Point point = run.get(i);
            int nextX = (int) Math.round(point.x);
            int nextY = (int) Math.round(point.y);
            if (nextX != x || nextY != y) {
                if (count == MAX_POINTS) {
                    addRecord(packets, type, data);
                    data.reset();
                    writeDelta(data, x);
                    writeDelta(data, y);
                    count = 1;
                }
                writeDelta(data, nextX - x);
                writeDelta(data, nextY - y);
                x = nextX;
                y = nextY;
                count++;
            }
        }
        if (count < 2) {
            return;
        }
        addRecord(packets, type, data);
    }

    private static void addRecord(List<byte[]> packets, int type, ByteArrayOutputStream data) {
        var record = new ByteArrayOutputStream();
        record.write(0x08);
        writeVarint(record, type);
        record.write(0x12);
        writeVarint(record, data.size());
        record.writeBytes(data.toByteArray());
        byte[] bytes = record.toByteArray();
        for (int offset = 0; offset < bytes.length; offset += 18) {
            int length = Math.min(18, bytes.length - offset);
            byte[] packet = new byte[length + 2];
            packet[0] = 0x1f;
            if (bytes.length <= 18) {
                packet[1] = 0x10;
            } else if (offset == 0) {
                packet[1] = 0x11;
            } else {
                packet[1] = (byte) (offset + length == bytes.length ? 0x13 : 0x12);
            }
            System.arraycopy(bytes, offset, packet, 2, length);
            packets.add(packet);
        }
    }

    private static void writeDelta(ByteArrayOutputStream stream, int delta) {
        writeVarint(stream, (delta << 1) ^ (delta >> 31));
    }

    private static void writeVarint(ByteArrayOutputStream stream, long value) {
        while ((value & ~0x7f) != 0) {
            stream.write((int) (value & 0x7f) | 0x80);
            value >>>= 7;
        }
        stream.write((int) value);
    }
}
