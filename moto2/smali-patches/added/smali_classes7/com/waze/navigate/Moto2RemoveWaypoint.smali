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
    invoke-static {v0}, Lg/a/c;->bh(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/navigate/DriveToNativeManager;
    new-instance v1, Lcom/waze/navigate/Moto2RemoveWaypoint;
    invoke-direct {v1, v0}, Lcom/waze/navigate/Moto2RemoveWaypoint;-><init>(Lcom/waze/navigate/DriveToNativeManager;)V
    new-instance v0, LMoto2WaypointRequest;
    invoke-direct {v0, v1}, LMoto2WaypointRequest;-><init>(Ljava/lang/Runnable;)V
    const-class v2, Lcom/waze/native_managers/WazeNativeLooperDispatcher;
    invoke-static {v2}, Lg/a/c;->bh(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v2
    check-cast v2, Lcom/waze/native_managers/WazeNativeLooperDispatcher;
    invoke-virtual {v2, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z
    return-void
.end method

.method public run()V
    .locals 2
    iget-object v0, p0, Lcom/waze/navigate/Moto2RemoveWaypoint;->driveTo:Lcom/waze/navigate/DriveToNativeManager;
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Lcom/waze/navigate/DriveToNativeManager;->rerouteNTV(Z)V
    return-void
.end method
