.class final LMoto2MapThemeUpdate;
.super Ljava/lang/Object;
.implements Lg/h/a/l;

.field private final darkTheme:Z

.method constructor <init>(Z)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-boolean p1, p0, LMoto2MapThemeUpdate;->darkTheme:Z
    return-void
.end method

.method public invoke(Ljava/lang/Object;)Ljava/lang/Object;
    .locals 1
    check-cast p1, LMoto2Button;
    iget-boolean v0, p0, LMoto2MapThemeUpdate;->darkTheme:Z
    invoke-virtual {p1, v0}, LMoto2Button;->setDarkTheme(Z)V
    sget-object v0, Lg/ab;->a:Lg/ab;
    return-object v0
.end method
