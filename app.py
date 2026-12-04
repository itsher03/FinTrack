
from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from datetime import date
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, datetime

import os

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get(
    'SECRET_KEY',
    'local-development-secret-key'
)

# Database configuration
database_url = os.environ.get('DATABASE_URL', 'sqlite:///fintrack.db')

if database_url.startswith('postgres://'):
    database_url = database_url.replace(
        'postgres://', 'postgresql+psycopg2://', 1
    )
elif database_url.startswith('postgresql://'):
    database_url = database_url.replace(
        'postgresql://', 'postgresql+psycopg2://', 1
    )

app.config['SQLALCHEMY_DATABASE_URI'] = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
    
# Transaction database model
class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    description = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    transaction_type = db.Column(db.String(20), nullable=False)
    date = db.Column(db.String(20), nullable=False)

class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    month = db.Column(db.String(7), nullable=False)
    amount = db.Column(db.Float, nullable=False)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            return "Email already registered. Please use another email."

        hashed_password = generate_password_hash(password)

        new_user = User(
            username=username,
            email=email,
            password=hashed_password
        )

        db.session.add(new_user)
        db.session.commit()

        return redirect(url_for('login'))

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('home'))

        return "Invalid email or password. Please try again."

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# Dashboard
@app.route('/budget', methods=['POST'])
@login_required
def set_budget():
    month = request.form.get('month')
    amount = request.form.get('amount')

    existing_budget = Budget.query.filter_by(
        user_id=current_user.id,
        month=month
    ).first()

    if existing_budget:
        existing_budget.amount = float(amount)
    else:
        new_budget = Budget(
            user_id=current_user.id,
            month=month,
            amount=float(amount)
        )
        db.session.add(new_budget)

    db.session.commit()

    return redirect(url_for('home'))

@app.route('/')
@login_required
def home():
    query = Transaction.query.filter_by(user_id=current_user.id)

    search = request.args.get('search', '')
    transaction_type = request.args.get('type', '')
    category = request.args.get('category', '')

    if search:
        query = query.filter(Transaction.description.ilike(f'%{search}%'))

    if transaction_type:
        query = query.filter_by(transaction_type=transaction_type)

    if category:
        query = query.filter(Transaction.category.ilike(f'%{category}%'))

    transactions = query.order_by(Transaction.id.desc()).all()

    income = sum(
        t.amount for t in transactions
        if t.transaction_type == 'Income'
    )

    expenses = sum(
        t.amount for t in transactions
        if t.transaction_type == 'Expense'
    )

    balance = income - expenses

    # Get current month's budget
    current_month = datetime.now().strftime('%Y-%m')

    budget = Budget.query.filter_by(
        user_id=current_user.id,
        month=current_month
    ).first()

    budget_amount = budget.amount if budget else 0
    remaining_budget = budget_amount - expenses

    # Calculate expenses by category
    category_expenses = {}

    for t in transactions:
        if t.transaction_type == 'Expense':
            category_expenses[t.category] = (
                category_expenses.get(t.category, 0) + t.amount
            )

    return render_template(
        'index.html',
        transactions=transactions,
        income=income,
        expenses=expenses,
        balance=balance,
        category_expenses=category_expenses,
        budget_amount=budget_amount,
        remaining_budget=remaining_budget
    )

# Add transaction
@app.route('/add_transaction', methods=['POST'])
@login_required
def add_transaction():

    description = request.form.get('description')
    category = request.form.get('category')
    amount = request.form.get('amount', type=float)
    transaction_type = request.form.get('transaction_type')

    if not description or not category or amount is None or amount <= 0:
        return "Please enter valid transaction details.", 400

    if transaction_type not in ['Income', 'Expense']:
        return "Invalid transaction type.", 400

    new_transaction = Transaction(
    description=description,
    category=category,
    amount=amount,
    transaction_type=transaction_type,
    date=date.today().strftime('%d %b %Y'),
    user_id=current_user.id
    )

    db.session.add(new_transaction)
    db.session.commit()

    return redirect(url_for('home'))


# Edit transaction
@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_transaction(id):
    transaction = Transaction.query.filter_by(
        id=id, user_id=current_user.id
    ).first_or_404()
    if transaction is None:
        return "Transaction not found", 404

    if request.method == 'POST':
        description = request.form.get('description')
        category = request.form.get('category')
        amount = request.form.get('amount', type=float)
        transaction_type = request.form.get('transaction_type')

        if not description or not category or amount is None or amount <= 0:
            return "Please enter valid transaction details.", 400

        if transaction_type not in ['Income', 'Expense']:
            return "Invalid transaction type.", 400

        transaction.description = description
        transaction.category = category
        transaction.amount = amount
        transaction.transaction_type = transaction_type

        db.session.commit()

        return redirect(url_for('home'))

    return render_template('edit.html', transaction=transaction)


# Delete transaction
@app.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete_transaction(id):
    transaction = Transaction.query.filter_by(
        id=id, user_id=current_user.id
    ).first_or_404()
    if transaction is not None:
        db.session.delete(transaction)
        db.session.commit()

    return redirect(url_for('home'))

# Create database tables
with app.app_context():
    db.create_all()


if __name__ == '__main__':
    app.run(debug=True, use_reloader=False, port=5001)