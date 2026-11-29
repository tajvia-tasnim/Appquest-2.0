from django.db import models

class University(models.Model):
    short_name = models.TextField()
    full_name = models.TextField()
    type = models.TextField(null=True)
    display_order = models.IntegerField()
    website = models.TextField(null=True)
    status = models.TextField()
    class Meta:
        managed = False
        db_table = "universities"

class Unit(models.Model):
    university = models.ForeignKey(University, on_delete=models.DO_NOTHING, db_column="university_id", related_name="units")
    name = models.TextField()
    session_year = models.IntegerField()
    fee_bdt = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    application_start = models.DateField(null=True)
    application_end = models.DateField(null=True)
    admit_card_date = models.DateField(null=True)
    exam_date = models.DateField(null=True)
    exam_date_text = models.TextField(null=True)
    requirements = models.TextField(null=True)
    class Meta:
        managed = False
        db_table = "units"

class EligibilityRule(models.Model):
    unit = models.ForeignKey(Unit, on_delete=models.DO_NOTHING, db_column="unit_id", related_name="rules")
    group_name = models.TextField()
    min_ssc = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    min_hsc = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    min_combined = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    min_pcm_total = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    min_each_pcm = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    min_english = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    min_pcme_total = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    min_biology = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    class Meta:
        managed = False
        db_table = "eligibility_rules"