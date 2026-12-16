from datetime import datetime
from factoryos.extensions import db


class Gauge(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    gauge_no = db.Column(
        db.String(50),
        unique=True,
        index=True
    )

    name = db.Column(db.String(200))

    gauge_type = db.Column(db.String(50))

    manufacturer = db.Column(db.String(100))

    serial_no = db.Column(db.String(100))

    location = db.Column(db.String(100))
    measuring_range = db.Column(db.String(100))
    resolution = db.Column(db.String(100))
    comment = db.Column(db.Text)
    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")

    status = db.Column(
        db.String(20),
        default="active",
        index=True
    )

    group_code = db.Column(db.String(3))
    variant = db.Column(db.String(10))
    internal_interval = db.Column(db.Integer)
    internal_last = db.Column(db.Date)
    internal_due = db.Column(db.Date)
    internal_failed = db.Column(db.Boolean)
    external_interval = db.Column(db.Integer)
    external_last = db.Column(db.Date)
    external_due = db.Column(db.Date)
    external_failed = db.Column(db.Boolean)

    # Legacy interval until explicit assignment. Overall dates remain available to inspection plans.
    calibration_interval = db.Column(db.Integer)

    last_calibration = db.Column(db.Date)

    next_calibration = db.Column(db.Date)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        index=True
    )

    calibrations = db.relationship(
        "GaugeCalibration",
        backref="gauge",
        lazy=True,
        cascade="all, delete-orphan"
    )


class GaugeCalibration(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    gauge_id = db.Column(
        db.Integer,
        db.ForeignKey("gauge.id"),
        index=True
    )

    inspection_scope = db.Column(db.String(10))
    interval_months = db.Column(db.Integer)
    calibration_date = db.Column(db.Date)

    next_calibration = db.Column(db.Date)

    result = db.Column(
        db.String(20),
        index=True
    )

    certificate_no = db.Column(db.String(100))

    note = db.Column(db.Text)
    laboratory = db.Column(db.String(150))
    recorded_by = db.Column(db.String(100))
    certificate_size = db.Column(db.Integer)
    certificate_pdf = db.deferred(db.Column(db.LargeBinary))

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        index=True
    )
