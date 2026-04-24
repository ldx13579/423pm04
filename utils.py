import math
from datetime import datetime, timedelta
from geopy.distance import geodesic
from config import Config
from models import db, Rider, Order, LocationHistory

def calculate_distance(lat1, lng1, lat2, lng2):
    if None in [lat1, lng1, lat2, lng2]:
        return 0.0
    return geodesic((lat1, lng1), (lat2, lng2)).kilometers

def is_night_time(dt=None):
    if dt is None:
        dt = datetime.now()
    hour = dt.hour
    return hour >= Config.NIGHT_SURCHARGE_START or hour < Config.NIGHT_SURCHARGE_END

def calculate_fare(distance, weight, is_urgent=False, has_insurance=False, 
                   insurance_value=0.0, dt=None):
    base_fare = Config.BASE_FARE
    
    distance_fee = 0.0
    if distance > 3:
        distance_fee = (distance - 3) * Config.DISTANCE_RATE
    
    weight_fee = 0.0
    if weight > 5:
        weight_fee = (weight - 5) * Config.WEIGHT_RATE
    
    night_surcharge = 0.0
    if is_night_time(dt):
        night_surcharge = Config.NIGHT_SURCHARGE
    
    urgent_surcharge = 0.0
    if is_urgent:
        urgent_surcharge = Config.URGENT_DELIVERY_SURCHARGE
    
    insurance_fee = 0.0
    if has_insurance and insurance_value > 0:
        actual_insurance = min(insurance_value, Config.MAX_INSURANCE_AMOUNT)
        insurance_fee = actual_insurance * Config.INSURANCE_RATE
        insurance_fee = max(insurance_fee, 1.0)
    
    total_amount = (base_fare + distance_fee + weight_fee + 
                    night_surcharge + urgent_surcharge + insurance_fee)
    
    return {
        'base_fare': round(base_fare, 2),
        'distance_fee': round(distance_fee, 2),
        'weight_fee': round(weight_fee, 2),
        'night_surcharge': round(night_surcharge, 2),
        'urgent_surcharge': round(urgent_surcharge, 2),
        'insurance_fee': round(insurance_fee, 2),
        'total_amount': round(total_amount, 2),
        'is_night_time': is_night_time(dt)
    }

def estimate_arrival_time(pickup_lat, pickup_lng, delivery_lat, delivery_lng, 
                          rider_lat=None, rider_lng=None):
    total_distance = calculate_distance(pickup_lat, pickup_lng, 
                                         delivery_lat, delivery_lng)
    
    if rider_lat and rider_lng:
        rider_to_pickup = calculate_distance(rider_lat, rider_lng, 
                                              pickup_lat, pickup_lng)
    else:
        rider_to_pickup = 2.0
    
    average_speed = 15.0
    total_time_minutes = ((rider_to_pickup + total_distance) / average_speed) * 60
    total_time_minutes += 20
    
    return datetime.now() + timedelta(minutes=total_time_minutes)

def find_nearest_available_rider(pickup_lat, pickup_lng, max_radius=None):
    if max_radius is None:
        max_radius = Config.DISPATCH_RADIUS
    
    available_riders = Rider.query.filter_by(is_available=True).all()
    
    if not available_riders:
        return None
    
    nearest_rider = None
    min_distance = float('inf')
    
    for rider in available_riders:
        if rider.current_lat is None or rider.current_lng is None:
            continue
        
        distance = calculate_distance(pickup_lat, pickup_lng,
                                      rider.current_lat, rider.current_lng)
        
        if distance <= max_radius and distance < min_distance:
            min_distance = distance
            nearest_rider = rider
    
    return nearest_rider

def dispatch_order(order):
    rider = find_nearest_available_rider(order.pickup_lat, order.pickup_lng)
    
    if rider:
        order.rider_id = rider.id
        order.status = 'dispatched'
        order.dispatched_at = datetime.now()
        order.estimated_arrival = estimate_arrival_time(
            order.pickup_lat, order.pickup_lng,
            order.delivery_lat, order.delivery_lng,
            rider.current_lat, rider.current_lng
        )
        db.session.commit()
        return rider
    else:
        return None

def generate_order_no():
    now = datetime.now()
    timestamp = now.strftime('%Y%m%d%H%M%S')
    import random
    suffix = str(random.randint(1000, 9999))
    return f'LD{timestamp}{suffix}'

def process_insurance_claim(order_id, claim_amount, claim_reason):
    order = Order.query.get(order_id)
    if not order or not order.has_insurance:
        return None, "订单不存在或未购买保价服务"
    
    if order.insurance_claim:
        return None, "该订单已提交理赔申请"
    
    payout_amount = min(claim_amount, order.insurance_amount)
    
    from models import InsuranceClaim
    claim = InsuranceClaim(
        order_id=order_id,
        claim_amount=claim_amount,
        claim_reason=claim_reason,
        status='pending',
        payout_amount=payout_amount
    )
    db.session.add(claim)
    db.session.commit()
    
    return claim, "理赔申请已提交"

def get_rider_track(order_id):
    order = Order.query.get(order_id)
    if not order or not order.rider_id:
        return []
    
    locations = LocationHistory.query.filter_by(
        rider_id=order.rider_id,
        order_id=order_id
    ).order_by(LocationHistory.timestamp.asc()).all()
    
    return [{'lat': loc.lat, 'lng': loc.lng, 'timestamp': loc.timestamp} 
            for loc in locations]
