import math
from datetime import datetime, timedelta, date
from geopy.distance import geodesic
from config import Config
from models import db, Rider, Order, LocationHistory, BatchDelivery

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
                   insurance_value=0.0, dt=None, is_batch_order=False, batch_order_count=0):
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
    
    batch_discount = 0.0
    if is_batch_order and batch_order_count > 1:
        batch_discount = total_amount * Config.BATCH_DELIVERY_DISCOUNT_PER_ORDER
        total_amount -= batch_discount
    
    return {
        'base_fare': round(base_fare, 2),
        'distance_fee': round(distance_fee, 2),
        'weight_fee': round(weight_fee, 2),
        'night_surcharge': round(night_surcharge, 2),
        'urgent_surcharge': round(urgent_surcharge, 2),
        'insurance_fee': round(insurance_fee, 2),
        'batch_discount': round(batch_discount, 2),
        'total_amount': round(total_amount, 2),
        'is_night_time': is_night_time(dt)
    }

def estimate_arrival_time(pickup_lat, pickup_lng, delivery_lat, delivery_lng, 
                          rider_lat=None, rider_lng=None, is_batch=False):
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
    
    if is_batch:
        total_time_minutes += 15
    
    return datetime.now() + timedelta(minutes=total_time_minutes)

def find_nearest_available_rider(pickup_lat, pickup_lng, max_radius=None, use_priority=True):
    if max_radius is None:
        max_radius = Config.DISPATCH_RADIUS
    
    available_riders = Rider.query.filter_by(is_available=True).all()
    
    if not available_riders:
        return None
    
    rider_scores = []
    
    for rider in available_riders:
        if rider.current_lat is None or rider.current_lng is None:
            continue
        
        distance = calculate_distance(pickup_lat, pickup_lng,
                                      rider.current_lat, rider.current_lng)
        
        if distance <= max_radius:
            if use_priority:
                score = (1 / (distance + 0.1)) * rider.dispatch_priority
            else:
                score = 1 / (distance + 0.1)
            
            rider_scores.append({
                'rider': rider,
                'distance': distance,
                'score': score
            })
    
    if not rider_scores:
        return None
    
    rider_scores.sort(key=lambda x: x['score'], reverse=True)
    return rider_scores[0]['rider']

def dispatch_order(order):
    rider = find_nearest_available_rider(order.pickup_lat, order.pickup_lng)
    
    if rider:
        order.rider_id = rider.id
        order.status = 'dispatched'
        order.dispatched_at = datetime.now()
        order.estimated_arrival = estimate_arrival_time(
            order.pickup_lat, order.pickup_lng,
            order.delivery_lat, order.delivery_lng,
            rider.current_lat, rider.current_lng,
            is_batch=order.is_batch_order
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

def generate_batch_no():
    now = datetime.now()
    timestamp = now.strftime('%Y%m%d%H%M%S')
    import random
    suffix = str(random.randint(100, 999))
    return f'BAT{timestamp}{suffix}'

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

def update_rider_credit_on_delivery(rider, order):
    rider.total_orders += 1
    rider.completed_orders += 1
    
    is_on_time = True
    if order.estimated_arrival and datetime.now() > order.estimated_arrival:
        is_on_time = False
        rider.credit_score = max(Config.CREDIT_SCORE_MIN, 
                                  rider.credit_score - Config.CREDIT_SCORE_LATE_DELIVERY_PENALTY)
        rider.add_credit_history(-Config.CREDIT_SCORE_LATE_DELIVERY_PENALTY, 
                                  '超时配送扣分', order.id)
    else:
        rider.on_time_deliveries += 1
        rider.credit_score = min(Config.CREDIT_SCORE_MAX, 
                                  rider.credit_score + Config.CREDIT_SCORE_ON_TIME_BONUS)
        rider.add_credit_history(Config.CREDIT_SCORE_ON_TIME_BONUS, 
                                  '准时配送加分', order.id)
    
    rider.credit_score = min(Config.CREDIT_SCORE_MAX, 
                              rider.credit_score + Config.CREDIT_SCORE_COMPLETION_BONUS)
    rider.add_credit_history(Config.CREDIT_SCORE_COMPLETION_BONUS, 
                              '完成订单加分', order.id)
    
    rider.calculate_dispatch_priority()
    db.session.commit()
    
    return is_on_time

def find_pending_batch_orders(pickup_lat, pickup_lng):
    if not Config.BATCH_DELIVERY_ENABLED:
        return []
    
    time_cutoff = datetime.now() - timedelta(
        minutes=Config.BATCH_DELIVERY_TIME_WINDOW_MINUTES
    )
    
    pending_orders = Order.query.filter(
        Order.status == 'pending',
        Order.is_batch_order == False,
        Order.is_urgent == False,
        Order.created_at >= time_cutoff
    ).all()
    
    batch_candidates = []
    for order in pending_orders:
        pickup_dist = calculate_distance(pickup_lat, pickup_lng,
                                          order.pickup_lat, order.pickup_lng)
        delivery_dist = calculate_distance(pickup_lat, pickup_lng,
                                            order.delivery_lat, order.delivery_lng)
        
        if (pickup_dist <= Config.BATCH_DELIVERY_MAX_DISTANCE and 
            delivery_dist <= Config.BATCH_DELIVERY_MAX_DISTANCE):
            batch_candidates.append({
                'order': order,
                'pickup_distance': pickup_dist,
                'delivery_distance': delivery_dist
            })
    
    batch_candidates.sort(key=lambda x: x['pickup_distance'])
    return batch_candidates[:Config.BATCH_DELIVERY_MAX_ORDERS - 1]

def create_batch_delivery(orders):
    if len(orders) < 2:
        return None
    
    total_pickup_lat = sum(o.pickup_lat for o in orders) / len(orders)
    total_pickup_lng = sum(o.pickup_lng for o in orders) / len(orders)
    total_delivery_lat = sum(o.delivery_lat for o in orders) / len(orders)
    total_delivery_lng = sum(o.delivery_lng for o in orders) / len(orders)
    
    center_lat = (total_pickup_lat + total_delivery_lat) / 2
    center_lng = (total_pickup_lng + total_delivery_lng) / 2
    
    estimated_distance = calculate_distance(total_pickup_lat, total_pickup_lng,
                                            total_delivery_lat, total_delivery_lng)
    
    batch = BatchDelivery(
        batch_no=generate_batch_no(),
        center_lat=center_lat,
        center_lng=center_lng,
        estimated_distance=estimated_distance,
        status='pending'
    )
    db.session.add(batch)
    db.session.flush()
    
    for order in orders:
        order.batch_id = batch.id
        order.is_batch_order = True
        
        original_fare = calculate_fare(
            order.distance, order.item_weight,
            order.is_urgent, order.has_insurance,
            order.insurance_amount
        )
        
        batch_fare = calculate_fare(
            order.distance, order.item_weight,
            order.is_urgent, order.has_insurance,
            order.insurance_amount,
            is_batch_order=True,
            batch_order_count=len(orders)
        )
        
        order.batch_discount = batch_fare['batch_discount']
        order.total_amount = batch_fare['total_amount']
    
    db.session.commit()
    return batch

def get_or_create_daily_goal(rider_id, goal_date=None):
    if goal_date is None:
        goal_date = date.today()
    
    from models import RiderDailyGoal
    
    goal = RiderDailyGoal.query.filter_by(
        rider_id=rider_id,
        goal_date=goal_date
    ).first()
    
    if not goal:
        goal = RiderDailyGoal(
            rider_id=rider_id,
            goal_date=goal_date,
            target_orders=10,
            bonus_tier1=Config.DAILY_GOAL_TIER1_ORDERS,
            bonus_tier1_amount=Config.DAILY_GOAL_TIER1_BONUS,
            bonus_tier2=Config.DAILY_GOAL_TIER2_ORDERS,
            bonus_tier2_amount=Config.DAILY_GOAL_TIER2_BONUS,
            bonus_tier3=Config.DAILY_GOAL_TIER3_ORDERS,
            bonus_tier3_amount=Config.DAILY_GOAL_TIER3_BONUS
        )
        db.session.add(goal)
        db.session.commit()
    
    return goal

def update_daily_goal_on_delivery(rider_id):
    goal = get_or_create_daily_goal(rider_id)
    goal.completed_orders += 1
    goal.calculate_bonus()
    db.session.commit()
    return goal

def calculate_address_change_price_diff(order, new_lat, new_lng):
    old_distance = order.distance
    new_distance = calculate_distance(
        order.pickup_lat, order.pickup_lng,
        new_lat, new_lng
    )
    
    distance_diff = new_distance - old_distance
    
    base_fare = calculate_fare(old_distance, order.item_weight)
    new_fare = calculate_fare(new_distance, order.item_weight)
    
    price_diff = new_fare['total_amount'] - base_fare['total_amount']
    
    return {
        'old_distance': old_distance,
        'new_distance': new_distance,
        'distance_diff': distance_diff,
        'price_diff': round(price_diff, 2),
        'new_total': round(base_fare['total_amount'] + price_diff, 2)
    }

def can_change_address(order):
    if order.status not in Config.ADDRESS_CHANGE_ALLOWED_STATUSES:
        return False, "当前订单状态不支持修改地址"
    
    if order.address_changed and not order.address_change_approved:
        return False, "已有待处理的地址修改申请"
    
    return True, None

def create_address_change_request(order, new_address, new_lat, new_lng, 
                                   new_recipient_name=None, new_recipient_phone=None):
    from models import AddressChangeRequest
    
    can_change, reason = can_change_address(order)
    if not can_change:
        return None, reason
    
    price_info = calculate_address_change_price_diff(order, new_lat, new_lng)
    
    if price_info['distance_diff'] > Config.ADDRESS_CHANGE_MAX_DISTANCE_INCREASE:
        return None, f"新地址距离增加超过 {Config.ADDRESS_CHANGE_MAX_DISTANCE_INCREASE} 公里，无法修改"
    
    request = AddressChangeRequest(
        order_id=order.id,
        old_address=order.delivery_address,
        old_lat=order.delivery_lat,
        old_lng=order.delivery_lng,
        new_address=new_address,
        new_lat=new_lat,
        new_lng=new_lng,
        new_recipient_name=new_recipient_name,
        new_recipient_phone=new_recipient_phone,
        distance_diff=price_info['distance_diff'],
        price_diff=price_info['price_diff'],
        status='pending'
    )
    
    db.session.add(request)
    
    if order.original_delivery_address is None:
        order.original_delivery_address = order.delivery_address
        order.original_delivery_lat = order.delivery_lat
        order.original_delivery_lng = order.delivery_lng
    
    order.address_changed = True
    
    db.session.commit()
    
    return request, "地址修改申请已提交"

def approve_address_change(request):
    if request.status != 'pending':
        return False, "该申请已处理"
    
    order = Order.query.get(request.order_id)
    
    order.delivery_address = request.new_address
    order.delivery_lat = request.new_lat
    order.delivery_lng = request.new_lng
    
    if request.new_recipient_name:
        order.recipient_name = request.new_recipient_name
    if request.new_recipient_phone:
        order.recipient_phone = request.new_recipient_phone
    
    order.address_change_approved = True
    order.address_change_price_diff = request.price_diff
    
    if request.price_diff > 0:
        order.total_amount += request.price_diff
    
    request.status = 'approved'
    request.responded_at = datetime.now()
    
    db.session.commit()
    return True, "地址修改已批准"

def reject_address_change(request, reason=""):
    if request.status != 'pending':
        return False, "该申请已处理"
    
    request.status = 'rejected'
    request.rider_response = reason
    request.responded_at = datetime.now()
    
    order = Order.query.get(request.order_id)
    order.address_changed = False
    
    db.session.commit()
    return True, "地址修改已拒绝"

def create_complaint(order_id, user_id, complaint_type, description, evidences=None):
    from models import Complaint
    
    order = Order.query.get(order_id)
    if not order:
        return None, "订单不存在"
    
    if order.sender_id != user_id:
        return None, "无权限操作此订单"
    
    complaint = Complaint(
        order_id=order_id,
        user_id=user_id,
        rider_id=order.rider_id,
        complaint_type=complaint_type,
        description=description,
        status='pending'
    )
    
    if evidences:
        if len(evidences) > 0:
            complaint.evidence_1 = evidences[0]
        if len(evidences) > 1:
            complaint.evidence_2 = evidences[1]
        if len(evidences) > 2:
            complaint.evidence_3 = evidences[2]
    
    db.session.add(complaint)
    db.session.commit()
    
    return complaint, "投诉已提交"
