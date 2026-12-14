from datetime import datetime

from factoryos.extensions import db


class DimensionReport(db.Model):
    __tablename__ = "qm_dimension_reports"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    reason = db.Column(db.String(30), nullable=False, index=True)
    reference = db.Column(db.String(160), nullable=False)
    article_no = db.Column(db.String(100), nullable=False)
    sample_count = db.Column(db.Integer, db.CheckConstraint("sample_count BETWEEN 1 AND 30"),
                             nullable=False, default=1, server_default="1")
    article_name = db.Column(db.String(200))
    tool_no = db.Column(db.String(100), nullable=False)
    measured_on = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    revision = db.Column(db.Integer, nullable=False, default=1)

    drawing = db.deferred(db.Column(db.LargeBinary))
    drawing_name = db.Column(db.String(255))
    drawing_width = db.Column(db.Integer)
    drawing_height = db.Column(db.Integer)
    points = db.relationship("DimensionResult", order_by="DimensionResult.sort_order",
                             cascade="all, delete-orphan")


class DimensionResult(db.Model):
    __tablename__ = "qm_dimension_report_results"

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("qm_dimension_reports.id"), nullable=False, index=True)
    sort_order = db.Column(db.Integer, nullable=False)
    pos_x = db.Column(db.Float)
    pos_y = db.Column(db.Float)
    rotation = db.Column(db.Float, nullable=False, default=0)

    name = db.Column(db.String(200), nullable=False)
    target_value = db.Column(db.String(50), nullable=False, default="")
    tolerance_minus = db.Column(db.String(50), nullable=False, default="")
    tolerance_plus = db.Column(db.String(50), nullable=False, default="")
    unit = db.Column(db.String(20), nullable=False, default="")
    readings = db.Column(db.JSON, nullable=False, default=list)
    note = db.Column(db.String(500), nullable=False, default="")
