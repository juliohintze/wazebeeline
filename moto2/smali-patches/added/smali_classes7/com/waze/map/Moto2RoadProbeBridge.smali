.class public final Lcom/waze/map/Moto2RoadProbeBridge;
.super Ljava/lang/Object;
.implements Lg/h/a/l;

.field private final kind:Ljava/lang/String;
.field private final latitude:I
.field private final longitude:I
.field private callback:Ljava/util/function/Consumer;

.method private constructor <init>(Ljava/lang/String;II)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/waze/map/Moto2RoadProbeBridge;->kind:Ljava/lang/String;
    iput p2, p0, Lcom/waze/map/Moto2RoadProbeBridge;->latitude:I
    iput p3, p0, Lcom/waze/map/Moto2RoadProbeBridge;->longitude:I
    return-void
.end method

.method public static query(Landroid/app/Activity;II)V
    .locals 3
    invoke-static {p0}, Lcom/waze/map/Moto2RoadProbeBridge;->manager(Landroid/app/Activity;)Lcom/waze/map/x;
    move-result-object v0

    new-instance v1, Lcom/waze/map/Moto2RoadProbeBridge;
    const-string v2, "intersection"
    invoke-direct {v1, v2, p1, p2}, Lcom/waze/map/Moto2RoadProbeBridge;-><init>(Ljava/lang/String;II)V
    invoke-virtual {v0, p1, p2, v1}, Lcom/waze/map/x;->f(IILg/h/a/l;)V

    new-instance v1, Lcom/waze/map/Moto2RoadProbeBridge;
    const-string v2, "nearest"
    invoke-direct {v1, v2, p1, p2}, Lcom/waze/map/Moto2RoadProbeBridge;-><init>(Ljava/lang/String;II)V
    invoke-virtual {v0, p1, p2, v1}, Lcom/waze/map/x;->g(IILg/h/a/l;)V
    return-void
.end method

.method private static manager(Landroid/app/Activity;)Lcom/waze/map/x;
    .locals 3
    check-cast p0, Lcom/waze/MainActivity;
    invoke-virtual {p0}, Lcom/waze/MainActivity;->getKoin()Lorg/a/d/a;
    move-result-object v0
    new-instance v1, Lg/h/b/m;
    const-class v2, Lcom/waze/map/r;
    invoke-direct {v1, v2}, Lg/h/b/m;-><init>(Ljava/lang/Class;)V
    invoke-virtual {v0, v1}, Lorg/a/d/a;->h(Lg/m/c;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/map/x;
    return-object v0
.end method

.method public static nearest(Landroid/app/Activity;IILjava/util/function/Consumer;)V
    .locals 3
    invoke-static {p0}, Lcom/waze/map/Moto2RoadProbeBridge;->manager(Landroid/app/Activity;)Lcom/waze/map/x;
    move-result-object v0
    new-instance v1, Lcom/waze/map/Moto2RoadProbeBridge;
    const-string v2, "nearest"
    invoke-direct {v1, v2, p1, p2}, Lcom/waze/map/Moto2RoadProbeBridge;-><init>(Ljava/lang/String;II)V
    iput-object p3, v1, Lcom/waze/map/Moto2RoadProbeBridge;->callback:Ljava/util/function/Consumer;
    invoke-virtual {v0, p1, p2, v1}, Lcom/waze/map/x;->g(IILg/h/a/l;)V
    return-void
.end method

.method public invoke(Ljava/lang/Object;)Ljava/lang/Object;
    .locals 3
    iget-object v0, p0, Lcom/waze/map/Moto2RoadProbeBridge;->callback:Ljava/util/function/Consumer;
    if-eqz v0, :log
    invoke-interface {v0, p1}, Ljava/util/function/Consumer;->accept(Ljava/lang/Object;)V
    goto :done
    :log
    iget-object v0, p0, Lcom/waze/map/Moto2RoadProbeBridge;->kind:Ljava/lang/String;
    iget v1, p0, Lcom/waze/map/Moto2RoadProbeBridge;->latitude:I
    iget v2, p0, Lcom/waze/map/Moto2RoadProbeBridge;->longitude:I
    invoke-static {v0, v1, v2, p1}, LMoto2RoadProbe;->log(Ljava/lang/String;IILjava/lang/Object;)V
    :done
    sget-object v0, Lg/ab;->a:Lg/ab;
    return-object v0
.end method
