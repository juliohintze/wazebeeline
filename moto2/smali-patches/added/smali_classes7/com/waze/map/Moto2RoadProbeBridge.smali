.class public final Lcom/waze/map/Moto2RoadProbeBridge;
.super Ljava/lang/Object;
.implements Lg/h/a/l;

.field private final callback:Ljava/util/function/Consumer;

.method private constructor <init>(Ljava/util/function/Consumer;)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/waze/map/Moto2RoadProbeBridge;->callback:Ljava/util/function/Consumer;
    return-void
.end method

.method private static manager()Lcom/waze/map/z;
    .locals 3
    invoke-static {}, Ld/c/a/d;->h()Lorg/a/d/a;
    move-result-object v0
    new-instance v1, Lg/h/b/m;
    const-class v2, Lcom/waze/map/s;
    invoke-direct {v1, v2}, Lg/h/b/m;-><init>(Ljava/lang/Class;)V
    invoke-virtual {v0, v1}, Lorg/a/d/a;->h(Lg/m/c;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/map/z;
    return-object v0
.end method

.method public static nearest(IILjava/util/function/Consumer;)V
    .locals 2
    invoke-static {}, Lcom/waze/map/Moto2RoadProbeBridge;->manager()Lcom/waze/map/z;
    move-result-object v0
    new-instance v1, Lcom/waze/map/Moto2RoadProbeBridge;
    invoke-direct {v1, p2}, Lcom/waze/map/Moto2RoadProbeBridge;-><init>(Ljava/util/function/Consumer;)V
    invoke-virtual {v0, p0, p1, v1}, Lcom/waze/map/z;->i(IILg/h/a/l;)V
    return-void
.end method

.method public invoke(Ljava/lang/Object;)Ljava/lang/Object;
    .locals 1
    iget-object v0, p0, Lcom/waze/map/Moto2RoadProbeBridge;->callback:Ljava/util/function/Consumer;
    invoke-interface {v0, p1}, Ljava/util/function/Consumer;->accept(Ljava/lang/Object;)V
    sget-object v0, Lg/ab;->a:Lg/ab;
    return-object v0
.end method
