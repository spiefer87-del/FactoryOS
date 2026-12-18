from datetime import datetime
from factoryos.extensions import db

class QualityInspectionCharacteristic(db.Model):
    __tablename__ = "qm_characteristics"

    id = db.Column(db.Integer, primary_key=True)

    section_id = db.Column(
        db.Integer,
        db.ForeignKey("qm_sections.id"),
        nullable=False,
        index=True
    )

    name = db.Column(db.String(200))

    target_value = db.Column(db.String(50))
    tolerance_minus = db.Column(db.String(50))
    tolerance_plus = db.Column(db.String(50))
    unit = db.Column(db.String(20))
    gauge_id = db.Column(db.Integer, db.ForeignKey("gauge.id", ondelete="RESTRICT"))
    gauge = db.relationship("Gauge")

    @property
    def instrument_label(self):
        return f"{self.gauge.gauge_no} · {self.gauge.name}" if self.gauge else "–"

    pos_x = db.Column(db.Float)
    pos_y = db.Column(db.Float)
    rotation = db.Column(db.Float, default=0)

    # WICHTIG
    sort_order = db.Column(db.Integer, default=0)

    @property
    def display_label(self):
        return f"Nr. {self.sort_order}" + (f" · {self.name}" if self.name else "")

    section = db.relationship(
        "QualityInspectionSection",
        back_populates="characteristics"
    )

class QualityInspectionDimensionSnippet(db.Model):
    __tablename__ = "qm_dimension_snippets"

    id = db.Column(db.Integer, primary_key=True)

    section_id = db.Column(
        db.Integer,
        db.ForeignKey("qm_sections.id"),
        nullable=False
    )

    image_path = db.Column(db.String(300))
    description = db.Column(db.String(300))
    annotations = db.Column(db.JSON)

    sort_order = db.Column(db.Integer, default=0)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    section = db.relationship(
        "QualityInspectionSection",
        back_populates="snippets"
    )
