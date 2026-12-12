class JobAufgabe(models.TextChoices):
    PROMOTE = "promote", "Promote"
    UNPROMOTE = "unpromote", "Unpromote"


class JobStatus(models.TextChoices):
    WARTEND = "wartend", "Wartend"
    ANGEMELDET = "angemeldet", "Angemeldet"
    VOLLZOGEN = "vollzogen", "Vollzogen"
    FEHLGESCHLAGEN = "fehlgeschlagen", "Fehlgeschlagen"
    ZURUECKGEZOGEN = "zurückgezogen", "Zurückgezogen"


class JobPostStatus(models.TextChoices):
    OK = "ok", "OK"
    FEHLGESCHLAGEN = "fehlgeschlagen", "Fehlgeschlagen"
    ENTFERNT = "entfernt", "Entfernt"


class Job(models.Model):
    """Ein promote/unpromote-Auftrag aus der Warteschlange (Jobs-API v1).

    Zyklus: ``wartend`` → (claim) → ``angemeldet`` → (PATCH) →
    ``vollzogen`` | ``fehlgeschlagen`` | ``zurückgezogen``.
    Abgelaufene Leases (``ablauf_zeit`` < jetzt ∧ ``angemeldet``) werden
    lazy beim nächsten GET/claim auf ``wartend`` zurückgesetzt.

    A7 / AUS GELAGERT: Diese Job-Modelle (und ihr Freitext-
    ``JobPost.plattform`` ohne FK) sind Annahme "Flohmarkt = auch Social-
    Media-Posting". Nach Rolf-Entscheidung 2026-12-11 ausgelagert: die
    Fachheit gehört hierher. Diese Datei ist der Referenz-Export aus
    flohmarkt/src/project/core/models.py (Stand 2026-12-11). Flohmarkt
    bedient die Jobs-API v1 weiter; dieser Export wird zur Quelle, sobald
    der Worker-Loop hier live geht — dann räumt flohmarkt ab (A7,
    docs/SCHULDEN.md).
    """

    aufgabe = models.CharField(max_length=20, choices=JobAufgabe.choices)
    artikel = models.ForeignKey(
        Artikel,
        on_delete=models.PROTECT,
        related_name="jobs",
    )
    status = models.CharField(
        max_length=20,
        choices=JobStatus.choices,
        default=JobStatus.WARTEND,
    )
    idempotenz_schluessel = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        unique=True,
        help_text="Optioneller Idempotenz-Schlüssel; Kollision → 409.",
    )
    angemeldet_am = models.DateTimeField(null=True, blank=True)
    ablauf_zeit = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Lease-Deadline (UTC). Null = kein aktives Lease.",
    )
    fehlermeldung = models.TextField(blank=True)

    erstellt_am = models.DateTimeField(auto_now_add=True)
    geaendert_am = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["erstellt_am"]
        verbose_name = "Job"
        verbose_name_plural = "Jobs"

    def __str__(self) -> str:
        return f"Job {self.pk} [{self.aufgabe}] {self.artikel_id} ({self.status})"

    @property
    def ist_lease_abgelaufen(self) -> bool:
        return (
            self.status == JobStatus.ANGEMELDET
            and self.ablauf_zeit is not None
            and timezone.now() >= self.ablauf_zeit
        )


class JobPost(models.Model):
    """Ein einzelnes (gemeldetes) Posting eines Jobs auf einer Plattform/Account.

    ``plattform``/``account_handle``/``post_id``/``url`` werden vom
    socialmedia-Client per PATCH gemeldet; flohmarkt persistiert sie.

    A7 / AUS GELAGERT: ``plattform`` ist Freitext (kein FK) — die
    Plattform-Wahrheit lebt in flohmarkt ``core.Plattform`` und wird hier
    bewusst nicht dupliziert (siehe dort docs/SCHULDEN.md A7).
    """

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="posts")
    plattform = models.CharField(max_length=50)
    account_handle = models.CharField(max_length=255)
    post_id = models.CharField(max_length=255)
    url = models.URLField(max_length=500)
    status = models.CharField(
        max_length=20,
        choices=JobPostStatus.choices,
        default=JobPostStatus.OK,
    )
    erstellt_am = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["erstellt_am"]
        verbose_name = "Job-Post"
        verbose_name_plural = "Job-Posts"
        constraints = [
            models.UniqueConstraint(
                fields=["job", "plattform", "account_handle", "post_id"],
                name="ein_post_pro_job_plattform_account",
            )
        ]

    def __str__(self) -> str:
        return f"Post {self.post_id} ({self.plattform}) → {self.status}"
