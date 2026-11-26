from django.db import models


# ==========================================================
# SERVICES
# ==========================================================

class Service(models.Model):
    id = models.BigAutoField(primary_key=True)
    nom = models.CharField(unique=True, max_length=150)
    description = models.TextField(blank=True, null=True)
    actif = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'service'

    def __str__(self):
        return self.nom


# ==========================================================
# UTILISATEURS
# ==========================================================

class Utilisateur(models.Model):
    id = models.BigAutoField(primary_key=True)
    service = models.ForeignKey(
        Service,
        models.DO_NOTHING,
        blank=True,
        null=True
    )
    username = models.CharField(unique=True, max_length=50)
    nom = models.CharField(max_length=100)
    prenom = models.CharField(blank=True, null=True, max_length=100)
    email = models.CharField(
        unique=True,
        max_length=150,
        blank=True,
        null=True
    )
    password = models.CharField(max_length=255)
    role = models.CharField(max_length=20)
    actif = models.BooleanField()
    date_creation = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'utilisateur'

    def __str__(self):
        return f"{self.prenom or ''} {self.nom}".strip()


# ==========================================================
# COURRIERS
# ==========================================================

class Courrier(models.Model):
    id = models.BigAutoField(primary_key=True)
    reference = models.CharField(unique=True, max_length=30)
    type = models.CharField(max_length=15)
    objet = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    date_courrier = models.DateField(blank=True, null=True)
    date_enregistrement = models.DateTimeField()
    date_reception = models.DateField(blank=True, null=True)
    date_expedition = models.DateField(blank=True, null=True)
    priorite = models.CharField(max_length=15)
    statut = models.CharField(max_length=30)
    expediteur_externe = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    destinataire_externe = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    mode_expedition = models.CharField(
        max_length=100,
        blank=True,
        null=True
    )
    service = models.ForeignKey(
        Service,
        models.DO_NOTHING,
        blank=True,
        null=True
    )
    enregistre_par = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING
    )
    emplacement_actuel = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    date_modification = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'courrier'

    def __str__(self):
        return f"{self.reference} - {self.objet}"


# ==========================================================
# AFFECTATIONS
# ==========================================================

class Affectation(models.Model):
    id = models.BigAutoField(primary_key=True)
    courrier = models.OneToOneField(
        Courrier,
        models.DO_NOTHING
    )
    agent = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING
    )
    affecte_par = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING,
        related_name='affectation_affecte_par_set'
    )
    date_affectation = models.DateTimeField()
    date_fin = models.DateTimeField(blank=True, null=True)
    observation = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'affectation'

    def __str__(self):
        return f"Affectation du courrier {self.courrier_id}"


# ==========================================================
# TRANSMISSIONS
# ==========================================================

class Transmission(models.Model):
    id = models.BigAutoField(primary_key=True)
    courrier = models.ForeignKey(
        Courrier,
        models.DO_NOTHING
    )
    expediteur = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING
    )
    destinataire = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING,
        related_name='transmission_destinataire_set'
    )
    date_transmission = models.DateTimeField()
    date_reception = models.DateTimeField(blank=True, null=True)
    statut = models.CharField(max_length=20)
    observation = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'transmission'


# ==========================================================
# ARCHIVES
# ==========================================================

class Archive(models.Model):
    id = models.BigAutoField(primary_key=True)
    courrier = models.OneToOneField(
        Courrier,
        models.DO_NOTHING
    )
    reference_archive = models.CharField(
        unique=True,
        max_length=100,
        blank=True,
        null=True
    )
    emplacement = models.CharField(max_length=255)
    date_archivage = models.DateField()
    observation = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'archive'


# ==========================================================
# DEMANDES DE CL├öTURE
# ==========================================================

class DemandeCloture(models.Model):
    id = models.BigAutoField(primary_key=True)
    courrier = models.OneToOneField(
        Courrier,
        models.DO_NOTHING
    )
    demandeur = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING
    )
    valideur = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING,
        related_name='demandecloture_valideur_set',
        blank=True,
        null=True
    )
    decision = models.CharField(max_length=20)
    date_demande = models.DateTimeField()
    date_decision = models.DateTimeField(blank=True, null=True)
    motif = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'demande_cloture'


# ==========================================================
# HISTORIQUE
# ==========================================================

class Historique(models.Model):
    id = models.BigAutoField(primary_key=True)
    courrier = models.ForeignKey(
        Courrier,
        models.DO_NOTHING
    )
    utilisateur = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING
    )
    action = models.CharField(max_length=100)
    ancienne_valeur = models.TextField(blank=True, null=True)
    nouvelle_valeur = models.TextField(blank=True, null=True)
    date_action = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'historique'


# ==========================================================
# NOTIFICATIONS
# ==========================================================

class Notification(models.Model):
    id = models.BigAutoField(primary_key=True)
    utilisateur = models.ForeignKey(
        Utilisateur,
        models.DO_NOTHING
    )
    courrier = models.ForeignKey(
        Courrier,
        models.DO_NOTHING,
        blank=True,
        null=True
    )
    message = models.TextField()
    type = models.CharField(max_length=50, blank=True, null=True)
    lue = models.BooleanField()
    date_creation = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'notification'


# ==========================================================
# NUM├ëROTATION
# ==========================================================

class NumeroSequence(models.Model):
    annee = models.IntegerField(primary_key=True)
    dernier_numero = models.BigIntegerField()

    class Meta:
        managed = False
        db_table = 'numero_sequence'

    def __str__(self):
        return f"{self.annee} : {self.dernier_numero}"
