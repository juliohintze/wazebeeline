.class public final LMoto2CopyCoordinates;
.super Ljava/lang/Object;
.implements Lg/h/a/a;

.field private final dismiss:Lg/h/a/a;
.field private final item:Lcom/waze/place/data/AddressItem;

.method public constructor <init>(Lg/h/a/a;Lcom/waze/map/main/bn;)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, LMoto2CopyCoordinates;->dismiss:Lg/h/a/a;
    invoke-virtual {p2}, Lcom/waze/map/main/bn;->c()Lcom/waze/place/data/AddressItem;
    move-result-object p2
    iput-object p2, p0, LMoto2CopyCoordinates;->item:Lcom/waze/place/data/AddressItem;
    return-void
.end method

.method public final invoke()Ljava/lang/Object;
    .locals 3
    iget-object v0, p0, LMoto2CopyCoordinates;->item:Lcom/waze/place/data/AddressItem;
    invoke-virtual {v0}, Lcom/waze/place/data/AddressItem;->getLatitudeInt()I
    move-result v1
    invoke-virtual {v0}, Lcom/waze/place/data/AddressItem;->getLongitudeInt()I
    move-result v2
    invoke-static {v1, v2}, LMoto2Waze;->copyCoordinates(II)V
    iget-object v0, p0, LMoto2CopyCoordinates;->dismiss:Lg/h/a/a;
    invoke-interface {v0}, Lg/h/a/a;->invoke()Ljava/lang/Object;
    sget-object v0, Lg/ab;->a:Lg/ab;
    return-object v0
.end method
