from factoryos.extensions import db


class PlanEditLock(db.Model):
    __tablename__ = "qm_edit_locks"

    plan_id = db.Column(db.Integer, db.ForeignKey("qm_plans.id", ondelete="CASCADE"), primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    username = db.Column(db.String(200), nullable=False)
    session_key = db.Column(db.String(64), nullable=False)
    expires = db.Column(db.Integer, nullable=False)
