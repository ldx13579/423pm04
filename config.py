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
