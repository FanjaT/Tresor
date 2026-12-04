
from django.db import models
from core.models import Courrier, Utilisateur


class PieceJointe(models.Model):
    id = models.BigAutoField(primary_key=True)

    courrier = models.ForeignKey(
        Courrier,
        on_delete=models.DO_NOTHING,
        db_column="courrier_id",
        related_name="pieces_jointes"
    )

    fichier = models.FileField(
        upload_to="courriers/%Y/%m/"
    )

    nom_original = models.CharField(max_length=255)

    type_mime = models.CharField(max_length=100)

    taille = models.BigIntegerField(default=0)

    ajoute_par = models.ForeignKey(
        Utilisateur,
        on_delete=models.DO_NOTHING,
        db_column="ajoute_par_id"
    )

    date_ajout = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "courriers_piecejointe"
        ordering = ["-date_ajout"]

    def __str__(self):
        return self.nom_original
