from datetime import datetime
from sqlalchemy import event
from factoryos.extensions import db
from .groups import DEFAULT_GROUPS


class Gauge(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    gauge_no = db.Column(
        db.String(50),
        unique=True,
        index=True
    )

    name = db.Column(db.String(200))

    gauge_type = db.Column(db.String(50))
    plan_usage = db.Column(db.String(12))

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

    group_code = db.Column(db.String(16))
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


class GaugeGroup(db.Model):
    __tablename__ = "gauge_group"
    id = db.Column(db.Integer, primary_key=True)
    group_code = db.Column(db.String(16), nullable=False, unique=True)
    name = db.Column(db.String(50), nullable=False)
    variant = db.Column(db.String(10), nullable=False, default="")
    internal_interval = db.Column(db.Integer)
    external_interval = db.Column(db.Integer)
    active = db.Column(db.Boolean, nullable=False, default=True)
    revision = db.Column(db.Integer, nullable=False, default=1)

    @property
    def title(self):
        return self.name + (" · " + self.variant if self.variant else "")


@event.listens_for(GaugeGroup.__table__, "after_create")
def seed_groups(table, connection, **kwargs):
    # Only on first creation. Renamed or disabled groups must survive later upgrades.
    connection.execute(table.insert(), [
        dict(group_code=code, name=item.name, variant=item.variant,
             internal_interval=item.months, external_interval=item.months)
        for code, item in DEFAULT_GROUPS.items()
    ])
