from datetime import datetime, date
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
    complaints = db.relationship('Complaint', backref='user', lazy='dynamic')
    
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
    
    credit_score = db.Column(db.Float, default=100.0)
    total_orders = db.Column(db.Integer, default=0)
    completed_orders = db.Column(db.Integer, default=0)
    on_time_deliveries = db.Column(db.Integer, default=0)
    negative_ratings = db.Column(db.Integer, default=0)
    dispatch_priority = db.Column(db.Float, default=1.0)
    
    orders = db.relationship('Order', backref='rider', lazy='dynamic',
                             foreign_keys='Order.rider_id')
    location_history = db.relationship('LocationHistory', backref='rider', 
                                        lazy='dynamic')
    daily_goals = db.relationship('RiderDailyGoal', backref='rider', lazy='dynamic')
    credit_history = db.relationship('RiderCreditHistory', backref='rider', lazy='dynamic')
    complaints_against = db.relationship('Complaint', backref='rider', lazy='dynamic',
                                          foreign_keys='Complaint.rider_id')
    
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
    
    def calculate_dispatch_priority(self):
        score = self.credit_score
        if self.total_orders > 0:
            completion_rate = self.completed_orders / self.total_orders
            score += completion_rate * 20
        
        if self.completed_orders > 0:
            on_time_rate = self.on_time_deliveries / self.completed_orders
            score += on_time_rate * 15
        
        score -= self.negative_ratings * 5
        
        self.dispatch_priority = max(0.1, score / 100.0)
        db.session.commit()
        return self.dispatch_priority
    
    def add_credit_history(self, score_change, reason, related_order_id=None):
        history = RiderCreditHistory(
            rider_id=self.id,
            score_change=score_change,
            new_score=self.credit_score,
            reason=reason,
            order_id=related_order_id
        )
        db.session.add(history)
        db.session.commit()

class BatchDelivery(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    batch_no = db.Column(db.String(20), unique=True, nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'))
    status = db.Column(db.String(20), default='pending')
    
    center_lat = db.Column(db.Float)
    center_lng = db.Column(db.Float)
    estimated_distance = db.Column(db.Float)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    dispatched_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    
    rider = db.relationship('Rider', backref='batches', lazy=True)
    orders = db.relationship('Order', backref='batch', lazy='dynamic')

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(20), unique=True, nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'))
    batch_id = db.Column(db.Integer, db.ForeignKey('batch_delivery.id'))
    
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
    
    original_delivery_address = db.Column(db.String(200))
    original_delivery_lat = db.Column(db.Float)
    original_delivery_lng = db.Column(db.Float)
    address_changed = db.Column(db.Boolean, default=False)
    address_change_approved = db.Column(db.Boolean, default=False)
    address_change_price_diff = db.Column(db.Float, default=0.0)
    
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
    
    is_batch_order = db.Column(db.Boolean, default=False)
    batch_discount = db.Column(db.Float, default=0.0)
    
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
    
    is_delivered_on_time = db.Column(db.Boolean)
    rider_rating = db.Column(db.Integer)
    
    cancelled_at = db.Column(db.DateTime)
    cancelled_by = db.Column(db.String(20))
    
    insurance_claim = db.relationship('InsuranceClaim', backref='order', 
                                       uselist=False, lazy=True)
    address_changes = db.relationship('AddressChangeRequest', backref='order', lazy='dynamic')
    complaints = db.relationship('Complaint', backref='order', lazy='dynamic')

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

class RiderCreditHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'), nullable=False)
    score_change = db.Column(db.Float, nullable=False)
    new_score = db.Column(db.Float, nullable=False)
    reason = db.Column(db.String(200), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class RiderDailyGoal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'), nullable=False)
    goal_date = db.Column(db.Date, nullable=False)
    
    target_orders = db.Column(db.Integer, default=10)
    completed_orders = db.Column(db.Integer, default=0)
    
    bonus_tier1 = db.Column(db.Integer, default=5)
    bonus_tier1_amount = db.Column(db.Float, default=20.0)
    bonus_tier2 = db.Column(db.Integer, default=10)
    bonus_tier2_amount = db.Column(db.Float, default=50.0)
    bonus_tier3 = db.Column(db.Integer, default=15)
    bonus_tier3_amount = db.Column(db.Float, default=100.0)
    
    bonus_earned = db.Column(db.Float, default=0.0)
    is_claimed = db.Column(db.Boolean, default=False)
    claimed_at = db.Column(db.DateTime)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    __table_args__ = (db.UniqueConstraint('rider_id', 'goal_date'),)
    
    def calculate_bonus(self):
        bonus = 0.0
        if self.completed_orders >= self.bonus_tier3:
            bonus = self.bonus_tier3_amount
        elif self.completed_orders >= self.bonus_tier2:
            bonus = self.bonus_tier2_amount
        elif self.completed_orders >= self.bonus_tier1:
            bonus = self.bonus_tier1_amount
        
        self.bonus_earned = bonus
        return bonus
    
    def get_next_tier_info(self):
        if self.completed_orders < self.bonus_tier1:
            return {
                'remaining': self.bonus_tier1 - self.completed_orders,
                'bonus': self.bonus_tier1_amount,
                'tier': 1
            }
        elif self.completed_orders < self.bonus_tier2:
            return {
                'remaining': self.bonus_tier2 - self.completed_orders,
                'bonus': self.bonus_tier2_amount,
                'tier': 2
            }
        elif self.completed_orders < self.bonus_tier3:
            return {
                'remaining': self.bonus_tier3 - self.completed_orders,
                'bonus': self.bonus_tier3_amount,
                'tier': 3
            }
        else:
            return {
                'remaining': 0,
                'bonus': 0,
                'tier': 4
            }

class AddressChangeRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    
    old_address = db.Column(db.String(200), nullable=False)
    old_lat = db.Column(db.Float)
    old_lng = db.Column(db.Float)
    
    new_address = db.Column(db.String(200), nullable=False)
    new_lat = db.Column(db.Float)
    new_lng = db.Column(db.Float)
    
    new_recipient_name = db.Column(db.String(50))
    new_recipient_phone = db.Column(db.String(20))
    
    distance_diff = db.Column(db.Float)
    price_diff = db.Column(db.Float, default=0.0)
    
    status = db.Column(db.String(20), default='pending')
    rider_response = db.Column(db.String(200))
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    responded_at = db.Column(db.DateTime)

class Complaint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'))
    
    complaint_type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(1000), nullable=False)
    
    evidence_1 = db.Column(db.String(200))
    evidence_2 = db.Column(db.String(200))
    evidence_3 = db.Column(db.String(200))
    
    status = db.Column(db.String(20), default='pending')
    admin_notes = db.Column(db.String(500))
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    
    COMPLAINT_TYPES = [
        ('late_delivery', '配送超时'),
        ('damaged_item', '物品损坏'),
        ('lost_item', '物品丢失'),
        ('rude_behavior', '服务态度差'),
        ('wrong_delivery', '送错地址'),
        ('refused_delivery', '拒绝配送'),
        ('other', '其他问题')
    ]
    
    STATUS_TYPES = [
        ('pending', '待处理'),
        ('investigating', '调查中'),
        ('resolved', '已解决'),
        ('rejected', '已驳回')
    ]
