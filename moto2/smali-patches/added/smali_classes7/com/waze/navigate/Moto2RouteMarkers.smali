.class public final Lcom/waze/navigate/Moto2RouteMarkers;
.super Ljava/lang/Object;

.method public static read(Lcom/waze/jni/protos/navigate/NavigationRoute;)LMoto2Route$Markers;
    .locals 6

    new-instance v0, LMoto2Route$Markers;
    invoke-direct {v0}, LMoto2Route$Markers;-><init>()V

    invoke-virtual {p0}, Lcom/waze/jni/protos/navigate/NavigationRoute;->getSegmentsCount()I
    move-result v1
    const/4 v2, 0x0
    :segments
    if-ge v2, v1, :read_events
    invoke-virtual {p0, v2}, Lcom/waze/jni/protos/navigate/NavigationRoute;->getSegments(I)Lcom/waze/jni/protos/RouteSegment;
    move-result-object v3
    invoke-virtual {v3}, Lcom/waze/jni/protos/RouteSegment;->getLengthMeters()I
    move-result v4
    invoke-virtual {v3}, Lcom/waze/jni/protos/RouteSegment;->getInstruction()Lcom/waze/jni/protos/NavigationInstruction;
    move-result-object v3
    invoke-static {v3}, Lcom/waze/navigate/Moto2RouteMarkers;->roundaboutExit(Lcom/waze/jni/protos/NavigationInstruction;)I
    move-result v5
    invoke-virtual {v3}, Lcom/waze/jni/protos/NavigationInstruction;->getInstructionCase()Lcom/waze/jni/protos/NavigationInstruction$InstructionCase;
    move-result-object v3
    if-eqz v3, :segment_length
    invoke-virtual {v3}, Ljava/lang/Enum;->name()Ljava/lang/String;
    move-result-object v3
    goto :add_segment
    :segment_length
    const-string v3, ""
    :add_segment
    invoke-virtual {v0, v4, v3, v5}, LMoto2Route$Markers;->addSegment(ILjava/lang/String;I)V
    add-int/lit8 v2, v2, 0x1
    goto :segments

    :read_events
    invoke-virtual {p0}, Lcom/waze/jni/protos/navigate/NavigationRoute;->getEventsCount()I
    move-result v1
    const/4 v2, 0x0
    :events
    if-ge v2, v1, :read_waypoints
    invoke-virtual {p0, v2}, Lcom/waze/jni/protos/navigate/NavigationRoute;->getEvents(I)Lcom/waze/jni/protos/navigate/EventOnRoute;
    move-result-object v3
    invoke-static {v0, v3}, Lcom/waze/navigate/Moto2RouteMarkers;->addCamera(LMoto2Route$Markers;Lcom/waze/jni/protos/navigate/EventOnRoute;)V
    add-int/lit8 v2, v2, 0x1
    goto :events

    :read_waypoints
    invoke-virtual {p0}, Lcom/waze/jni/protos/navigate/NavigationRoute;->getWaypointsCount()I
    move-result v1
    const/4 v2, 0x0
    :waypoints
    if-ge v2, v1, :done
    invoke-virtual {p0, v2}, Lcom/waze/jni/protos/navigate/NavigationRoute;->getWaypoints(I)Lcom/waze/jni/protos/navigate/RouteWaypoint;
    move-result-object v3
    invoke-virtual {v3}, Lcom/waze/jni/protos/navigate/RouteWaypoint;->hasDistanceToWaypointMeters()Z
    move-result v4
    if-eqz v4, :waypoint_coordinate
    invoke-virtual {v3}, Lcom/waze/jni/protos/navigate/RouteWaypoint;->getDistanceToWaypointMeters()Lcom/google/w/ec;
    move-result-object v4
    invoke-virtual {v4}, Lcom/google/w/ec;->getValue()I
    move-result v4
    invoke-virtual {v0, v4}, LMoto2Route$Markers;->addWaypointDistance(I)V
    :waypoint_coordinate
    invoke-virtual {v3}, Lcom/waze/jni/protos/navigate/RouteWaypoint;->hasCoordinate()Z
    move-result v4
    if-eqz v4, :next_waypoint
    invoke-virtual {v3}, Lcom/waze/jni/protos/navigate/RouteWaypoint;->getCoordinate()Lcom/waze/jni/protos/Position$IntPosition;
    move-result-object v3
    invoke-virtual {v3}, Lcom/waze/jni/protos/Position$IntPosition;->getLatitude()I
    move-result v4
    invoke-virtual {v3}, Lcom/waze/jni/protos/Position$IntPosition;->getLongitude()I
    move-result v3
    invoke-virtual {v0, v4, v3}, LMoto2Route$Markers;->addStop(II)V
    :next_waypoint
    add-int/lit8 v2, v2, 0x1
    goto :waypoints
    :done
    return-object v0
.end method

.method private static roundaboutExit(Lcom/waze/jni/protos/NavigationInstruction;)I
    .locals 1

    invoke-virtual {p0}, Lcom/waze/jni/protos/NavigationInstruction;->hasRoundaboutEnter()Z
    move-result v0
    if-eqz v0, :check_exit
    invoke-virtual {p0}, Lcom/waze/jni/protos/NavigationInstruction;->getRoundaboutEnter()Lcom/waze/jni/protos/NavigationInstruction$RoundaboutEnter;
    move-result-object v0
    invoke-virtual {v0}, Lcom/waze/jni/protos/NavigationInstruction$RoundaboutEnter;->getRoundaboutExitNumber()I
    move-result v0
    return v0
    :check_exit
    invoke-virtual {p0}, Lcom/waze/jni/protos/NavigationInstruction;->hasRoundaboutExit()Z
    move-result v0
    if-eqz v0, :no_exit
    invoke-virtual {p0}, Lcom/waze/jni/protos/NavigationInstruction;->getRoundaboutExit()Lcom/waze/jni/protos/NavigationInstruction$RoundaboutExit;
    move-result-object v0
    invoke-virtual {v0}, Lcom/waze/jni/protos/NavigationInstruction$RoundaboutExit;->getRoundaboutExitNumber()I
    move-result v0
    return v0
    :no_exit
    const/4 v0, 0x0
    return v0
.end method

.method private static addCamera(LMoto2Route$Markers;Lcom/waze/jni/protos/navigate/EventOnRoute;)V
    .locals 2

    invoke-virtual {p1}, Lcom/waze/jni/protos/navigate/EventOnRoute;->getAlertTypeValue()I
    move-result v0
    const/16 v1, 0xa
    if-ne v0, v1, :done
    invoke-virtual {p1}, Lcom/waze/jni/protos/navigate/EventOnRoute;->hasLocation()Z
    move-result v0
    if-eqz v0, :try_start_position
    invoke-virtual {p1}, Lcom/waze/jni/protos/navigate/EventOnRoute;->getLocation()Lcom/waze/jni/protos/Position$IntPosition;
    move-result-object v0
    goto :add
    :try_start_position
    invoke-virtual {p1}, Lcom/waze/jni/protos/navigate/EventOnRoute;->hasPosStart()Z
    move-result v0
    if-eqz v0, :try_geometry
    invoke-virtual {p1}, Lcom/waze/jni/protos/navigate/EventOnRoute;->getPosStart()Lcom/waze/jni/protos/Position$IntPosition;
    move-result-object v0
    goto :add
    :try_geometry
    invoke-virtual {p1}, Lcom/waze/jni/protos/navigate/EventOnRoute;->getGeometry()Lcom/waze/jni/protos/navigate/PolylineGeometry;
    move-result-object v0
    invoke-virtual {v0}, Lcom/waze/jni/protos/navigate/PolylineGeometry;->getPositionCount()I
    move-result v1
    if-eqz v1, :done
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Lcom/waze/jni/protos/navigate/PolylineGeometry;->getPosition(I)Lcom/waze/jni/protos/Position$IntPosition;
    move-result-object v0
    :add
    invoke-virtual {v0}, Lcom/waze/jni/protos/Position$IntPosition;->getLatitude()I
    move-result v1
    invoke-virtual {v0}, Lcom/waze/jni/protos/Position$IntPosition;->getLongitude()I
    move-result v0
    invoke-virtual {p0, v1, v0}, LMoto2Route$Markers;->addCamera(II)V
    :done
    return-void
.end method

.method public static onAlertPopup(Lcom/waze/jni/protos/rtalerts/RtAlertItem;)V
    .locals 5

    invoke-virtual {p0}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getTypeValue()I
    move-result v0
    invoke-virtual {p0}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->hasLatitude()Z
    move-result v1
    invoke-virtual {p0}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->hasLongitude()Z
    move-result v2
    invoke-virtual {p0}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getLatitude()I
    move-result v3
    invoke-virtual {p0}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getLongitude()I
    move-result v4
    invoke-static {v0, v1, v2, v3, v4}, LMoto2Waze;->onRadarPopup(IZZII)V
    return-void
.end method
