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
    invoke-static {}, Lcom/waze/NativeManager;->getInstance()Lcom/waze/NativeManager;
    move-result-object v0
    new-instance v1, Lcom/waze/navigate/Moto2StopNavigation;
    invoke-direct {v1}, Lcom/waze/navigate/Moto2StopNavigation;-><init>()V
    invoke-virtual {v0, v1}, Lcom/waze/NativeManager;->PostRunnable(Ljava/lang/Runnable;)Z
    return-void
.end method

.method public run()V
    .locals 1
    invoke-static {}, Lcom/waze/NativeManager;->getInstance()Lcom/waze/NativeManager;
    move-result-object v0
    invoke-virtual {v0}, Lcom/waze/NativeManagerBase;->StopFollow()V
    invoke-virtual {v0}, Lcom/waze/NativeManagerBase;->stopNavigation()V
    return-void
.end method
