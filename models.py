from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    orders = db.relationship('Order', backref='sender', lazy='dynamic',
                             foreign_keys='Order.sender_id')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Rider(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(50), nullable=False)
    is_available = db.Column(db.Boolean, default=True)
    current_lat = db.Column(db.Float)
    current_lng = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    orders = db.relationship('Order', backref='rider', lazy='dynamic',
                             foreign_keys='Order.rider_id')
    location_history = db.relationship('LocationHistory', backref='rider', 
                                        lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def update_location(self, lat, lng):
        self.current_lat = lat
        self.current_lng = lng
        location = LocationHistory(rider_id=self.id, lat=lat, lng=lng)
        db.session.add(location)
        db.session.commit()

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(20), unique=True, nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'))
    
    pickup_address = db.Column(db.String(200), nullable=False)
    pickup_lat = db.Column(db.Float)
    pickup_lng = db.Column(db.Float)
    pickup_name = db.Column(db.String(50), nullable=False)
    pickup_phone = db.Column(db.String(20), nullable=False)
    
    delivery_address = db.Column(db.String(200), nullable=False)
    delivery_lat = db.Column(db.Float)
    delivery_lng = db.Column(db.Float)
    recipient_name = db.Column(db.String(50), nullable=False)
    recipient_phone = db.Column(db.String(20), nullable=False)
    
    item_description = db.Column(db.String(200), nullable=False)
    item_weight = db.Column(db.Float, nullable=False)
    item_value = db.Column(db.Float, default=0.0)
    
    distance = db.Column(db.Float, nullable=False)
    base_fare = db.Column(db.Float, nullable=False)
    weight_fee = db.Column(db.Float, default=0.0)
    distance_fee = db.Column(db.Float, default=0.0)
    night_surcharge = db.Column(db.Float, default=0.0)
    urgent_surcharge = db.Column(db.Float, default=0.0)
    insurance_fee = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, nullable=False)
    
    is_urgent = db.Column(db.Boolean, default=False)
    has_insurance = db.Column(db.Boolean, default=False)
    insurance_amount = db.Column(db.Float, default=0.0)
    
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    dispatched_at = db.Column(db.DateTime)
    accepted_at = db.Column(db.DateTime)
    pickup_at = db.Column(db.DateTime)
    delivery_at = db.Column(db.DateTime)
    estimated_arrival = db.Column(db.DateTime)
    
    pickup_photo = db.Column(db.String(200))
    pickup_signature = db.Column(db.Text)
    delivery_photo = db.Column(db.String(200))
    delivery_signature = db.Column(db.Text)
    
    insurance_claim = db.relationship('InsuranceClaim', backref='order', 
                                       uselist=False, lazy=True)

class LocationHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'), nullable=False)
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'))

class InsuranceClaim(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), unique=True, nullable=False)
    claim_amount = db.Column(db.Float, nullable=False)
    claim_reason = db.Column(db.String(500), nullable=False)
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    payout_amount = db.Column(db.Float)
