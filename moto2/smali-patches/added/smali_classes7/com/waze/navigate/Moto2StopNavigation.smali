.class public final Lcom/waze/navigate/Moto2StopNavigation;
.super Ljava/lang/Object;
.implements Ljava/lang/Runnable;

.method private constructor <init>()V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public static request()V
    .locals 2
    const-class v0, Lcom/waze/native_managers/WazeNativeLooperDispatcher;
    invoke-static {v0}, Lg/a/c;->bh(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/native_managers/WazeNativeLooperDispatcher;
    new-instance v1, Lcom/waze/navigate/Moto2StopNavigation;
    invoke-direct {v1}, Lcom/waze/navigate/Moto2StopNavigation;-><init>()V
    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z
    return-void
.end method

.method public run()V
    .locals 1
    const-class v0, Lcom/waze/navigate/ActiveNavigationRouteNativeManager;
    invoke-static {v0}, Lg/a/c;->bh(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/navigate/ActiveNavigationRouteNativeManager;
    invoke-virtual {v0}, Lcom/waze/navigate/ActiveNavigationRouteNativeManager;->stopNavigationNTV()V
    return-void
.end method
