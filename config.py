import os

basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'logistics-delivery-secret-key-2024'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(basedir, 'logistics.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    BASE_FARE = 8.0
    DISTANCE_RATE = 2.5
    WEIGHT_RATE = 1.0
    NIGHT_SURCHARGE_START = 22
    NIGHT_SURCHARGE_END = 6
    NIGHT_SURCHARGE = 5.0
    URGENT_DELIVERY_SURCHARGE = 8.0
    
    INSURANCE_RATE = 0.01
    MAX_INSURANCE_AMOUNT = 10000.0
    
    DISPATCH_RADIUS = 5.0
    
    SIMULATION_LAT = 31.2304
    SIMULATION_LNG = 121.4737
    
    CREDIT_SCORE_BASE = 100.0
    CREDIT_SCORE_MIN = 0.0
    CREDIT_SCORE_MAX = 150.0
    
    CREDIT_SCORE_ON_TIME_BONUS = 2.0
    CREDIT_SCORE_COMPLETION_BONUS = 1.0
    CREDIT_SCORE_NEGATIVE_RATING_PENALTY = 5.0
    CREDIT_SCORE_LATE_DELIVERY_PENALTY = 3.0
    CREDIT_SCORE_CANCEL_PENALTY = 10.0
    
    BATCH_DELIVERY_ENABLED = True
    BATCH_DELIVERY_MAX_ORDERS = 4
    BATCH_DELIVERY_MAX_DISTANCE = 2.0
    BATCH_DELIVERY_DISCOUNT_PER_ORDER = 0.15
    BATCH_DELIVERY_RIDER_BONUS_PER_ORDER = 2.0
    BATCH_DELIVERY_TIME_WINDOW_MINUTES = 10
    
    ADDRESS_CHANGE_ALLOWED_STATUSES = ['dispatched', 'accepted', 'picked_up']
    ADDRESS_CHANGE_MAX_DISTANCE_INCREASE = 5.0
    ADDRESS_CHANGE_RIDER_APPROVAL_REQUIRED = True
    
    DAILY_GOAL_TIER1_ORDERS = 5
    DAILY_GOAL_TIER1_BONUS = 20.0
    DAILY_GOAL_TIER2_ORDERS = 10
    DAILY_GOAL_TIER2_BONUS = 50.0
    DAILY_GOAL_TIER3_ORDERS = 15
    DAILY_GOAL_TIER3_BONUS = 100.0
    
    MAX_COMPLAINT_EVIDENCES = 3
    COMPLAINT_TYPES = [
        ('late_delivery', '配送超时'),
        ('damaged_item', '物品损坏'),
        ('lost_item', '物品丢失'),
        ('rude_behavior', '服务态度差'),
        ('wrong_delivery', '送错地址'),
        ('refused_delivery', '拒绝配送'),
        ('other', '其他问题')
    ]
