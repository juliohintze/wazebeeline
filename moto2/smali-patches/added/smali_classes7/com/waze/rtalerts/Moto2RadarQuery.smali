.class public final Lcom/waze/rtalerts/Moto2RadarQuery;
.super Ljava/lang/Object;
.implements Ljava/lang/Runnable;
.implements Lg/h/a/l;

.field private final manager:Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;

.method public static install(Lcom/waze/MainActivity;)V
    .locals 3
    :try_start
    invoke-virtual {p0}, Lcom/waze/MainActivity;->getKoin()Lorg/a/d/a;
    move-result-object v0
    new-instance v1, Lg/h/b/m;
    const-class v2, Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;
    invoke-direct {v1, v2}, Lg/h/b/m;-><init>(Ljava/lang/Class;)V
    invoke-virtual {v0, v1}, Lorg/a/d/a;->h(Lg/m/c;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;
    new-instance v1, Lcom/waze/rtalerts/Moto2RadarQuery;
    invoke-direct {v1, v0}, Lcom/waze/rtalerts/Moto2RadarQuery;-><init>(Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;)V
    invoke-static {v1}, LMoto2Waze;->setRadarQuery(Ljava/lang/Runnable;)V
    :try_end
    .catch Ljava/lang/RuntimeException; {:try_start .. :try_end} :unavailable
    return-void
    :unavailable
    move-exception v0
    const-string v1, "Moto2Radar"
    const-string v2, "Native route query unavailable"
    invoke-static {v1, v2, v0}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I
    return-void
.end method

.method public constructor <init>(Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/waze/rtalerts/Moto2RadarQuery;->manager:Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;
    return-void
.end method

.method public run()V
    .locals 1
    iget-object v0, p0, Lcom/waze/rtalerts/Moto2RadarQuery;->manager:Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;
    invoke-virtual {v0, p0}, Lcom/waze/rtalerts/RtAlertsOnRouteNativeManager;->b(Lg/h/a/l;)V
    return-void
.end method

.method public invoke(Ljava/lang/Object;)Ljava/lang/Object;
    .locals 10
    if-eqz p1, :no_snapshot
    check-cast p1, Lcom/waze/jni/protos/rtalerts/RtAlertItemList;
    new-instance v0, Ljava/util/ArrayList;
    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V
    new-instance v9, Ljava/util/ArrayList;
    invoke-direct {v9}, Ljava/util/ArrayList;-><init>()V
    invoke-virtual {p1}, Lcom/waze/jni/protos/rtalerts/RtAlertItemList;->getRtAlertItemCount()I
    move-result v1
    const/4 v2, 0x0
    :loop
    if-ge v2, v1, :publish
    invoke-virtual {p1, v2}, Lcom/waze/jni/protos/rtalerts/RtAlertItemList;->getRtAlertItem(I)Lcom/waze/jni/protos/rtalerts/RtAlertItem;
    move-result-object v3
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getTypeValue()I
    move-result v4
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getIcon()Ljava/lang/String;
    move-result-object v5
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getImageId()Ljava/lang/String;
    move-result-object v6
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->hasLatitude()Z
    move-result v7
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->hasLongitude()Z
    move-result v8
    invoke-static {v4, v5, v6, v7, v8}, LMoto2Waze;->observeRadarListItem(ILjava/lang/String;Ljava/lang/String;ZZ)V
    if-eqz v7, :next
    if-eqz v8, :next
    const/4 v7, 0x1
    if-eq v4, v7, :police
    # RtAlertItem.Type.PERSONAL_SAFETY
    const/16 v7, 0x18
    if-eq v4, v7, :personal_safety
    invoke-static {v4, v5, v6}, LMoto2Waze;->isRadarListItem(ILjava/lang/String;Ljava/lang/String;)Z
    move-result v4
    if-eqz v4, :next
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getLatitude()I
    move-result v4
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getLongitude()I
    move-result v5
    new-instance v6, LMoto2Route$Camera;
    invoke-direct {v6, v4, v5}, LMoto2Route$Camera;-><init>(II)V
    invoke-interface {v0, v6}, Ljava/util/List;->add(Ljava/lang/Object;)Z
    goto :next
    :personal_safety
    const/4 v8, 0x1
    goto :report
    :police
    const/4 v8, 0x0
    :report
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getId()I
    move-result v4
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getLatitude()I
    move-result v5
    invoke-virtual {v3}, Lcom/waze/jni/protos/rtalerts/RtAlertItem;->getLongitude()I
    move-result v6
    new-instance v7, LMoto2Route$RouteReport;
    invoke-direct {v7, v4, v5, v6, v8}, LMoto2Route$RouteReport;-><init>(IIIZ)V
    invoke-interface {v9, v7}, Ljava/util/List;->add(Ljava/lang/Object;)Z
    :next
    add-int/lit8 v2, v2, 0x1
    goto :loop
    :publish
    invoke-static {v0, v9, v1}, LMoto2Waze;->onRadarSnapshot(Ljava/util/List;Ljava/util/List;I)V
    :no_snapshot
    sget-object v0, Lg/ab;->a:Lg/ab;
    return-object v0
.end method
