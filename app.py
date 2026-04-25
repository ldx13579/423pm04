from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from datetime import datetime, date
from config import Config
from models import db, User, Rider, Order, LocationHistory, AddressChangeRequest, RiderCreditHistory, RiderDailyGoal, Complaint
from utils import (
    calculate_distance, calculate_fare, estimate_arrival_time,
    dispatch_order, generate_order_no, get_rider_track,
    find_nearest_available_rider, process_insurance_claim,
    update_rider_credit_on_delivery, update_daily_goal_on_delivery,
    get_or_create_daily_goal, can_change_address, create_address_change_request,
    approve_address_change, reject_address_change, calculate_address_change_price_diff,
    create_complaint, find_pending_batch_orders, create_batch_delivery, generate_batch_no
)

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

with app.app_context():
    db.create_all()

@login_manager.user_loader
def load_user(user_id):
    user_type = session.get('user_type')
    if user_type == 'user':
        return User.query.get(int(user_id))
    elif user_type == 'rider':
        return Rider.query.get(int(user_id))
    return None

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user_type = request.form.get('user_type')
        
        if user_type == 'user':
            user = User.query.filter_by(username=username).first()
            if user and user.check_password(password):
                session['user_type'] = 'user'
                login_user(user)
                return redirect(url_for('user_dashboard'))
        else:
            rider = Rider.query.filter_by(username=username).first()
            if rider and rider.check_password(password):
                session['user_type'] = 'rider'
                login_user(rider)
                return redirect(url_for('rider_dashboard'))
        
        flash('用户名或密码错误')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        name = request.form.get('name')
        phone = request.form.get('phone')
        user_type = request.form.get('user_type')
        
        if user_type == 'user':
            if User.query.filter_by(username=username).first():
                flash('用户名已存在')
                return redirect(url_for('register'))
            
            user = User(username=username, name=name, phone=phone)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            
            flash('注册成功，请登录')
            return redirect(url_for('login'))
        else:
            if Rider.query.filter_by(username=username).first():
                flash('用户名已存在')
                return redirect(url_for('register'))
            
            rider = Rider(
                username=username, name=name, phone=phone,
                current_lat=Config.SIMULATION_LAT,
                current_lng=Config.SIMULATION_LNG
            )
            rider.set_password(password)
            db.session.add(rider)
            db.session.commit()
            
            flash('注册成功，请登录')
            return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    session.pop('user_type', None)
    return redirect(url_for('index'))

@app.route('/user/dashboard')
@login_required
def user_dashboard():
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    orders = Order.query.filter_by(sender_id=current_user.id).order_by(
        Order.created_at.desc()
    ).limit(10).all()
    
    return render_template('user_dashboard.html', orders=orders)

@app.route('/user/order', methods=['GET', 'POST'])
@login_required
def create_order():
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        pickup_address = request.form.get('pickup_address')
        pickup_name = request.form.get('pickup_name')
        pickup_phone = request.form.get('pickup_phone')
        delivery_address = request.form.get('delivery_address')
        recipient_name = request.form.get('recipient_name')
        recipient_phone = request.form.get('recipient_phone')
        item_description = request.form.get('item_description')
        item_weight = float(request.form.get('item_weight', 0))
        item_value = float(request.form.get('item_value', 0))
        is_urgent = request.form.get('is_urgent') == 'on'
        has_insurance = request.form.get('has_insurance') == 'on'
        insurance_value = float(request.form.get('insurance_value', 0)) if has_insurance else 0
        
        pickup_lat = Config.SIMULATION_LAT + 0.01
        pickup_lng = Config.SIMULATION_LNG + 0.02
        delivery_lat = Config.SIMULATION_LAT + 0.05
        delivery_lng = Config.SIMULATION_LNG + 0.06
        
        distance = calculate_distance(pickup_lat, pickup_lng, delivery_lat, delivery_lng)
        fare = calculate_fare(
            distance, item_weight, is_urgent, 
            has_insurance, insurance_value
        )
        
        order = Order(
            order_no=generate_order_no(),
            sender_id=current_user.id,
            pickup_address=pickup_address,
            pickup_lat=pickup_lat,
            pickup_lng=pickup_lng,
            pickup_name=pickup_name,
            pickup_phone=pickup_phone,
            delivery_address=delivery_address,
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
            recipient_name=recipient_name,
            recipient_phone=recipient_phone,
            item_description=item_description,
            item_weight=item_weight,
            item_value=item_value,
            distance=distance,
            base_fare=fare['base_fare'],
            weight_fee=fare['weight_fee'],
            distance_fee=fare['distance_fee'],
            night_surcharge=fare['night_surcharge'],
            urgent_surcharge=fare['urgent_surcharge'],
            insurance_fee=fare['insurance_fee'],
            total_amount=fare['total_amount'],
            is_urgent=is_urgent,
            has_insurance=has_insurance,
            insurance_amount=insurance_value if has_insurance else 0,
            status='pending'
        )
        
        db.session.add(order)
        db.session.commit()
        
        rider = dispatch_order(order)
        
        if rider:
            flash(f'订单创建成功！已派单给骑手 {rider.name}')
        else:
            flash('订单创建成功！正在为您寻找骑手...')
        
        return redirect(url_for('order_detail', order_id=order.id))
    
    return render_template('create_order.html')

@app.route('/user/order/<int:order_id>')
@login_required
def order_detail(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return redirect(url_for('user_dashboard'))
    
    track = get_rider_track(order_id)
    
    return render_template('order_detail.html', order=order, track=track)

@app.route('/api/calculate_fare', methods=['POST'])
def api_calculate_fare():
    data = request.json
    distance = float(data.get('distance', 0))
    weight = float(data.get('weight', 0))
    is_urgent = data.get('is_urgent', False)
    has_insurance = data.get('has_insurance', False)
    insurance_value = float(data.get('insurance_value', 0))
    
    fare = calculate_fare(distance, weight, is_urgent, has_insurance, insurance_value)
    return jsonify(fare)

@app.route('/rider/dashboard')
@login_required
def rider_dashboard():
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    pending_orders = Order.query.filter(
        Order.rider_id == current_user.id,
        Order.status.in_(['accepted', 'picked_up'])
    ).all()
    
    completed_orders = Order.query.filter(
        Order.rider_id == current_user.id,
        Order.status == 'delivered'
    ).order_by(Order.delivery_at.desc()).limit(10).all()
    
    return render_template('rider_dashboard.html', 
                         pending_orders=pending_orders,
                         completed_orders=completed_orders,
                         rider=current_user)

@app.route('/rider/orders')
@login_required
def rider_orders():
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    dispatched_orders = Order.query.filter_by(
        rider_id=current_user.id,
        status='dispatched'
    ).all()
    
    return render_template('rider_orders.html', orders=dispatched_orders)

@app.route('/rider/order/<int:order_id>/accept', methods=['POST'])
@login_required
def accept_order(order_id):
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.rider_id != current_user.id or order.status != 'dispatched':
        return jsonify({'success': False, 'message': '无法接单'})
    
    order.status = 'accepted'
    order.accepted_at = datetime.now()
    db.session.commit()
    
    return jsonify({'success': True, 'message': '接单成功'})

@app.route('/rider/order/<int:order_id>/reject', methods=['POST'])
@login_required
def reject_order(order_id):
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.rider_id != current_user.id or order.status != 'dispatched':
        return jsonify({'success': False, 'message': '无法拒单'})
    
    order.rider_id = None
    order.status = 'pending'
    order.dispatched_at = None
    db.session.commit()
    
    rider = dispatch_order(order)
    
    return jsonify({'success': True, 'message': '已拒单'})

@app.route('/rider/order/<int:order_id>/pickup', methods=['POST'])
@login_required
def pickup_order(order_id):
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.rider_id != current_user.id or order.status != 'accepted':
        return jsonify({'success': False, 'message': '无法取件'})
    
    signature = request.form.get('signature')
    order.status = 'picked_up'
    order.pickup_at = datetime.now()
    order.pickup_signature = signature
    db.session.commit()
    
    location = LocationHistory(
        rider_id=current_user.id,
        lat=order.pickup_lat,
        lng=order.pickup_lng,
        order_id=order.id
    )
    db.session.add(location)
    db.session.commit()
    
    return jsonify({'success': True, 'message': '取件成功'})

@app.route('/rider/order/<int:order_id>/deliver', methods=['POST'])
@login_required
def deliver_order(order_id):
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.rider_id != current_user.id or order.status != 'picked_up':
        return jsonify({'success': False, 'message': '无法送达'})
    
    signature = request.form.get('signature')
    order.status = 'delivered'
    order.delivery_at = datetime.now()
    order.delivery_signature = signature
    
    is_on_time = True
    if order.estimated_arrival and datetime.now() > order.estimated_arrival:
        is_on_time = False
    order.is_delivered_on_time = is_on_time
    
    db.session.commit()
    
    location = LocationHistory(
        rider_id=current_user.id,
        lat=order.delivery_lat,
        lng=order.delivery_lng,
        order_id=order.id
    )
    db.session.add(location)
    db.session.commit()
    
    update_rider_credit_on_delivery(current_user, order)
    update_daily_goal_on_delivery(current_user.id)
    
    return jsonify({'success': True, 'message': '送达成功'})

@app.route('/rider/update_location', methods=['POST'])
@login_required
def update_rider_location():
    if session.get('user_type') != 'rider':
        return jsonify({'success': False})
    
    data = request.json
    lat = float(data.get('lat'))
    lng = float(data.get('lng'))
    
    current_user.update_location(lat, lng)
    
    return jsonify({'success': True})

@app.route('/api/order/<int:order_id>/track')
def api_order_track(order_id):
    order = Order.query.get_or_404(order_id)
    
    if not order.rider_id:
        return jsonify({'error': '订单尚未派单'})
    
    rider = Rider.query.get(order.rider_id)
    track = get_rider_track(order_id)
    
    status_text = {
        'pending': '等待派单',
        'dispatched': '已派单',
        'accepted': '骑手已接单',
        'picked_up': '已取件',
        'delivered': '已送达'
    }
    
    return jsonify({
        'order_no': order.order_no,
        'status': order.status,
        'status_text': status_text.get(order.status, '未知'),
        'rider': {
            'name': rider.name if rider else None,
            'phone': rider.phone if rider else None,
            'lat': rider.current_lat if rider else None,
            'lng': rider.current_lng if rider else None
        },
        'pickup': {
            'lat': order.pickup_lat,
            'lng': order.pickup_lng,
            'address': order.pickup_address
        },
        'delivery': {
            'lat': order.delivery_lat,
            'lng': order.delivery_lng,
            'address': order.delivery_address
        },
        'track': track,
        'estimated_arrival': order.estimated_arrival.isoformat() if order.estimated_arrival else None
    })

@app.route('/user/order/<int:order_id>/claim', methods=['POST'])
@login_required
def submit_claim(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    claim_amount = float(request.form.get('claim_amount', 0))
    claim_reason = request.form.get('claim_reason', '')
    
    claim, message = process_insurance_claim(order_id, claim_amount, claim_reason)
    
    if claim:
        return jsonify({'success': True, 'message': message})
    else:
        return jsonify({'success': False, 'message': message})

@app.route('/user/order/<int:order_id>/cancel', methods=['POST'])
@login_required
def cancel_order(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作此订单'})
    
    if order.status == 'delivered':
        return jsonify({'success': False, 'message': '已完成的订单无法取消'})
    
    if order.status == 'picked_up':
        return jsonify({'success': False, 'message': '骑手已取件，无法取消。请联系客服处理'})
    
    if order.status == 'accepted':
        return jsonify({'success': False, 'message': '骑手已接单，如需取消请先联系骑手或客服'})
    
    old_rider_id = order.rider_id
    
    order.status = 'cancelled'
    order.cancelled_at = datetime.now()
    order.cancelled_by = 'user'
    
    if old_rider_id:
        rider = Rider.query.get(old_rider_id)
        if rider:
            rider.credit_score = min(Config.CREDIT_SCORE_MAX, 
                                      rider.credit_score + Config.CREDIT_SCORE_COMPLETION_BONUS)
            rider.add_credit_history(Config.CREDIT_SCORE_COMPLETION_BONUS, 
                                      '用户取消订单，信用分补偿', order.id)
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': '订单已取消'})

@app.route('/rider/daily_goal')
@login_required
def rider_daily_goal():
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    goal = get_or_create_daily_goal(current_user.id)
    next_tier = goal.get_next_tier_info()
    
    return jsonify({
        'goal_date': goal.goal_date.isoformat(),
        'target_orders': goal.target_orders,
        'completed_orders': goal.completed_orders,
        'bonus_earned': goal.bonus_earned,
        'is_claimed': goal.is_claimed,
        'next_tier': next_tier,
        'tiers': {
            'tier1': {'orders': goal.bonus_tier1, 'bonus': goal.bonus_tier1_amount},
            'tier2': {'orders': goal.bonus_tier2, 'bonus': goal.bonus_tier2_amount},
            'tier3': {'orders': goal.bonus_tier3, 'bonus': goal.bonus_tier3_amount}
        }
    })

@app.route('/rider/credit_history')
@login_required
def rider_credit_history():
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    history = RiderCreditHistory.query.filter_by(
        rider_id=current_user.id
    ).order_by(RiderCreditHistory.created_at.desc()).limit(20).all()
    
    return jsonify({
        'current_score': current_user.credit_score,
        'dispatch_priority': current_user.dispatch_priority,
        'total_orders': current_user.total_orders,
        'completed_orders': current_user.completed_orders,
        'on_time_deliveries': current_user.on_time_deliveries,
        'negative_ratings': current_user.negative_ratings,
        'history': [{
            'score_change': h.score_change,
            'new_score': h.new_score,
            'reason': h.reason,
            'created_at': h.created_at.isoformat()
        } for h in history]
    })

@app.route('/user/order/<int:order_id>/can_change_address', methods=['GET'])
@login_required
def can_change_order_address(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    can_change, reason = can_change_address(order)
    
    return jsonify({
        'can_change': can_change,
        'message': reason,
        'current_address': order.delivery_address
    })

@app.route('/user/order/<int:order_id>/calculate_address_change', methods=['POST'])
@login_required
def calculate_address_change(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    data = request.json
    new_lat = float(data.get('new_lat', Config.SIMULATION_LAT + 0.08))
    new_lng = float(data.get('new_lng', Config.SIMULATION_LNG + 0.1))
    
    price_info = calculate_address_change_price_diff(order, new_lat, new_lng)
    
    return jsonify({
        'success': True,
        'old_distance': price_info['old_distance'],
        'new_distance': price_info['new_distance'],
        'distance_diff': price_info['distance_diff'],
        'price_diff': price_info['price_diff'],
        'new_total': price_info['new_total'],
        'max_allowed_increase': Config.ADDRESS_CHANGE_MAX_DISTANCE_INCREASE
    })

@app.route('/user/order/<int:order_id>/request_address_change', methods=['POST'])
@login_required
def request_address_change(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    new_address = request.form.get('new_address', '')
    new_recipient_name = request.form.get('new_recipient_name')
    new_recipient_phone = request.form.get('new_recipient_phone')
    
    new_lat = float(request.form.get('new_lat', Config.SIMULATION_LAT + 0.08))
    new_lng = float(request.form.get('new_lng', Config.SIMULATION_LNG + 0.1))
    
    request_obj, message = create_address_change_request(
        order, new_address, new_lat, new_lng,
        new_recipient_name, new_recipient_phone
    )
    
    if request_obj:
        return jsonify({
            'success': True,
            'message': message,
            'request_id': request_obj.id,
            'price_diff': request_obj.price_diff
        })
    else:
        return jsonify({'success': False, 'message': message})

@app.route('/rider/address_change_requests')
@login_required
def rider_address_change_requests():
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    orders = Order.query.filter(
        Order.rider_id == current_user.id,
        Order.status.in_(['dispatched', 'accepted', 'picked_up']),
        Order.address_changed == True
    ).all()
    
    request_list = []
    for order in orders:
        req = AddressChangeRequest.query.filter_by(
            order_id=order.id,
            status='pending'
        ).first()
        if req:
            request_list.append({
                'request_id': req.id,
                'order_no': order.order_no,
                'order_id': order.id,
                'old_address': req.old_address,
                'new_address': req.new_address,
                'distance_diff': req.distance_diff,
                'price_diff': req.price_diff,
                'created_at': req.created_at.isoformat()
            })
    
    return jsonify({'success': True, 'requests': request_list})

@app.route('/rider/address_change/<int:request_id>/approve', methods=['POST'])
@login_required
def approve_address_change_request(request_id):
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    req = AddressChangeRequest.query.get_or_404(request_id)
    order = Order.query.get(req.order_id)
    
    if order.rider_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    success, message = approve_address_change(req)
    
    return jsonify({'success': success, 'message': message})

@app.route('/rider/address_change/<int:request_id>/reject', methods=['POST'])
@login_required
def reject_address_change_request(request_id):
    if session.get('user_type') != 'rider':
        return redirect(url_for('index'))
    
    req = AddressChangeRequest.query.get_or_404(request_id)
    order = Order.query.get(req.order_id)
    
    if order.rider_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    reason = request.form.get('reason', '')
    success, message = reject_address_change(req, reason)
    
    return jsonify({'success': success, 'message': message})

@app.route('/user/order/<int:order_id>/complaint', methods=['POST'])
@login_required
def submit_complaint(order_id):
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    order = Order.query.get_or_404(order_id)
    
    if order.sender_id != current_user.id:
        return jsonify({'success': False, 'message': '无权限操作'})
    
    if order.status != 'delivered':
        return jsonify({'success': False, 'message': '只能对已完成的订单进行投诉'})
    
    complaint_type = request.form.get('complaint_type', 'other')
    description = request.form.get('description', '')
    
    evidences = []
    for i in range(1, 4):
        file = request.files.get(f'evidence_{i}')
        if file and file.filename:
            evidences.append(file.filename)
    
    complaint, message = create_complaint(
        order_id, current_user.id,
        complaint_type, description,
        evidences if evidences else None
    )
    
    if complaint:
        return jsonify({
            'success': True,
            'message': message,
            'complaint_id': complaint.id
        })
    else:
        return jsonify({'success': False, 'message': message})

@app.route('/user/complaints')
@login_required
def user_complaints():
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    complaints = Complaint.query.filter_by(
        user_id=current_user.id
    ).order_by(Complaint.created_at.desc()).limit(20).all()
    
    return jsonify({
        'success': True,
        'complaints': [{
            'id': c.id,
            'order_no': c.order.order_no if c.order else None,
            'complaint_type': c.complaint_type,
            'description': c.description,
            'status': c.status,
            'created_at': c.created_at.isoformat(),
            'resolved_at': c.resolved_at.isoformat() if c.resolved_at else None
        } for c in complaints]
    })

@app.route('/api/complaint_types')
def get_complaint_types():
    return jsonify({
        'success': True,
        'types': Config.COMPLAINT_TYPES
    })

@app.route('/api/batch_orders', methods=['POST'])
@login_required
def check_batch_orders():
    if session.get('user_type') != 'user':
        return redirect(url_for('index'))
    
    data = request.json
    pickup_lat = float(data.get('pickup_lat', Config.SIMULATION_LAT + 0.01))
    pickup_lng = float(data.get('pickup_lng', Config.SIMULATION_LNG + 0.02))
    
    batch_candidates = find_pending_batch_orders(pickup_lat, pickup_lng)
    
    if batch_candidates:
        return jsonify({
            'success': True,
            'can_batch': True,
            'batch_discount': Config.BATCH_DELIVERY_DISCOUNT_PER_ORDER * 100,
            'candidate_count': len(batch_candidates),
            'candidates': [{
                'order_no': c['order'].order_no,
                'pickup_distance': round(c['pickup_distance'], 2),
                'delivery_distance': round(c['delivery_distance'], 2)
            } for c in batch_candidates]
        })
    else:
        return jsonify({
            'success': True,
            'can_batch': False,
            'message': '当前附近暂无可拼单的订单'
        })

if __name__ == '__main__':
    app.run(debug=True, port=5000)
