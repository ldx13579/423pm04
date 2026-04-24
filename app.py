from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from datetime import datetime
from config import Config
from models import db, User, Rider, Order, LocationHistory
from utils import (
    calculate_distance, calculate_fare, estimate_arrival_time,
    dispatch_order, generate_order_no, get_rider_track,
    find_nearest_available_rider, process_insurance_claim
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
        Order.status.in_(['dispatched', 'accepted', 'picked_up'])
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
    db.session.commit()
    
    location = LocationHistory(
        rider_id=current_user.id,
        lat=order.delivery_lat,
        lng=order.delivery_lng,
        order_id=order.id
    )
    db.session.add(location)
    db.session.commit()
    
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

if __name__ == '__main__':
    app.run(debug=True, port=5000)
