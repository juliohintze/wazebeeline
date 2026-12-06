.class public final Lcom/waze/navigate/Moto2RemoveWaypoint;
.super Ljava/lang/Object;
.implements Ljava/lang/Runnable;

.field private final driveTo:Lcom/waze/navigate/DriveToNativeManager;

.method private constructor <init>(Lcom/waze/navigate/DriveToNativeManager;)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/waze/navigate/Moto2RemoveWaypoint;->driveTo:Lcom/waze/navigate/DriveToNativeManager;
    return-void
.end method

.method public static request()V
    .locals 3
    const-class v0, Lcom/waze/navigate/DriveToNativeManager;
    invoke-static {v0}, Lkotlinx/coroutines/db;->u(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/navigate/DriveToNativeManager;
    new-instance v1, Lcom/waze/navigate/Moto2RemoveWaypoint;
    invoke-direct {v1, v0}, Lcom/waze/navigate/Moto2RemoveWaypoint;-><init>(Lcom/waze/navigate/DriveToNativeManager;)V
    invoke-static {}, Lcom/waze/NativeManager;->getInstance()Lcom/waze/NativeManager;
    move-result-object v2
    invoke-virtual {v2, v1}, Lcom/waze/NativeManager;->PostRunnable(Ljava/lang/Runnable;)Z
    return-void
.end method

.method public run()V
    .locals 2
    iget-object v0, p0, Lcom/waze/navigate/Moto2RemoveWaypoint;->driveTo:Lcom/waze/navigate/DriveToNativeManager;
    invoke-virtual {v0}, Lcom/waze/navigate/DriveToNativeManager;->isNavigatingToWaypointNTV()Z
    move-result v1
    if-eqz v1, :done

    invoke-static {}, LMoto2Waze;->onWaypointSkipStarted()V

    # The test build's native dispatcher reserves this value for skipping a waypoint.
    const/16 v1, 0x4a01
    invoke-virtual {v0, v1}, Lcom/waze/navigate/DriveToNativeManager;->resumeNavigationNTV(I)V

    # Recalculate from the current position after navigation advances past the stop.
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Lcom/waze/navigate/DriveToNativeManager;->rerouteNTV(Z)V

    const-string v0, "Moto2Ble"
    const-string v1, "Requested waypoint removal and route recalculation"
    invoke-static {v0, v1}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    :done
    return-void
.end method
