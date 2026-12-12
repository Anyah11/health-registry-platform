from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime
import csv
import base64
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import io
import os
from dotenv import load_dotenv

from matplotlib.path import Path

def patched_deepcopy(self, memo):
    return Path(self.vertices.copy(), self.codes.copy() if self.codes is not None else None)

Path.__deepcopy__ = patched_deepcopy

load_dotenv()

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URI', 'sqlite:///health_registry.db')
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

REGION_MAP = {
    'CA': 'ca-central-1 (Montreal, Canada)',
    'AU': 'ap-southeast-2 (Sydney, Australia)',
    'CH': 'eu-central-2 (Zurich, Switzerland)'
}


# ============================================
# DATABASE MODELS
# ============================================

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), default='RESEARCHER')  # ADMIN, RESEARCHER, AUDITOR
    jurisdiction = db.Column(db.String(10), default='CA')  # CA, AU, CH


class Participant(db.Model):
    id = db.Column(db.String(50), primary_key=True)  # De-identified Subject ID (e.g., SUBJ-CA-001)
    jurisdiction = db.Column(db.String(10), nullable=False, default='CA')  # CA, AU, CH
    site_name = db.Column(db.String(100), nullable=False)
    cohort = db.Column(db.String(100), nullable=False)
    dob = db.Column(db.Date, nullable=False)
    sex = db.Column(db.String(15), nullable=False)
    status = db.Column(db.String(20), default='ACTIVE')  # ACTIVE, COMPLETED, WITHDRAWN
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    observations = db.relationship('Observation', backref='participant', lazy=True, cascade='all, delete-orphan')

    def get_latest_score(self):
        latest = Observation.query.filter_by(participant_id=self.id).order_by(Observation.recorded_date.desc()).first()
        return latest.metric_value if latest else None


class Observation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.String(50), db.ForeignKey('participant.id'), nullable=False)
    metric_name = db.Column(db.String(100), nullable=False, default='Symptom Severity Score')
    metric_value = db.Column(db.Float, nullable=False)
    recorded_date = db.Column(db.Date, nullable=False)


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    username = db.Column(db.String(80), nullable=False)
    action = db.Column(db.String(50), nullable=False)
    resource_id = db.Column(db.String(100), nullable=True)
    jurisdiction = db.Column(db.String(10), nullable=True)
    details = db.Column(db.String(255), nullable=True)


def log_audit(username, action, resource_id=None, jurisdiction=None, details=None):
    entry = AuditLog(
        username=username,
        action=action,
        resource_id=resource_id,
        jurisdiction=jurisdiction,
        details=details
    )
    db.session.add(entry)
    db.session.commit()


# ============================================
# AUTHENTICATION DECORATORS
# ============================================

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please sign in to access the registry.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        user = User.query.get(session['user_id'])
        if not user or user.role != 'ADMIN':
            flash('Administrator privileges required.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function


# ============================================
# ROUTES
# ============================================

@app.route('/')
def index():
    return redirect(url_for('dashboard') if 'user_id' in session else url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password, password):
            session['user_id'] = user.id
            session['username'] = user.username
            session['role'] = user.role
            session['jurisdiction'] = user.jurisdiction
            log_audit(user.username, 'LOGIN', 'SESSION', user.jurisdiction, f'Role: {user.role}')
            flash('Authenticated successfully.', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid credentials.', 'danger')

    return render_template('login.html')


@app.route('/logout')
def logout():
    if 'username' in session:
        log_audit(session['username'], 'LOGOUT', 'SESSION', session.get('jurisdiction'))
    session.clear()
    flash('Signed out.', 'info')
    return redirect(url_for('login'))


@app.route('/dashboard')
@login_required
def dashboard():
    user = User.query.get(session['user_id'])
    selected_region = request.args.get('region', 'ALL')

    query = Participant.query
    if user.role != 'ADMIN':
        query = query.filter_by(jurisdiction=user.jurisdiction)
    elif selected_region != 'ALL':
        query = query.filter_by(jurisdiction=selected_region)

    participants = query.order_by(Participant.created_at.desc()).all()
    active_count = sum(1 for p in participants if p.status == 'ACTIVE')
    completed_count = sum(1 for p in participants if p.status == 'COMPLETED')

    return render_template(
        'dashboard.html',
        participants=participants,
        active_count=active_count,
        completed_count=completed_count,
        region_map=REGION_MAP,
        selected_region=selected_region,
        user=user
    )


@app.route('/participants/enroll', methods=['GET', 'POST'])
@login_required
def enroll_participant():
    user = User.query.get(session['user_id'])
    if request.method == 'POST':
        subject_id = request.form.get('subject_id').strip().upper()
        jurisdiction = request.form.get('jurisdiction') if user.role == 'ADMIN' else user.jurisdiction

        if Participant.query.get(subject_id):
            flash('Subject ID already exists in registry.', 'danger')
            return redirect(url_for('enroll_participant'))

        participant = Participant(
            id=subject_id,
            jurisdiction=jurisdiction,
            site_name=request.form.get('site_name'),
            cohort=request.form.get('cohort'),
            dob=datetime.strptime(request.form.get('dob'), '%Y-%m-%d').date(),
            sex=request.form.get('sex'),
            status='ACTIVE',
            notes=request.form.get('notes')
        )
        db.session.add(participant)
        db.session.commit()

        log_audit(user.username, 'ENROLL_PARTICIPANT', subject_id, jurisdiction, f'Routed to {REGION_MAP[jurisdiction]}')
        flash(f'Participant {subject_id} enrolled and routed to {REGION_MAP[jurisdiction]}.', 'success')
        return redirect(url_for('dashboard'))

    return render_template('enroll_participant.html', region_map=REGION_MAP, user=user)


@app.route('/participants/<subject_id>', methods=['GET', 'POST'])
@login_required
def participant_detail(subject_id):
    user = User.query.get(session['user_id'])
    participant = Participant.query.get_or_404(subject_id)

    if user.role != 'ADMIN' and participant.jurisdiction != user.jurisdiction:
        flash('Access denied: cross-jurisdiction data access restricted.', 'danger')
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        obs = Observation(
            participant_id=participant.id,
            metric_name=request.form.get('metric_name'),
            metric_value=float(request.form.get('metric_value')),
            recorded_date=datetime.strptime(request.form.get('recorded_date'), '%Y-%m-%d').date()
        )
        db.session.add(obs)
        db.session.commit()
        log_audit(user.username, 'ADD_OBSERVATION', participant.id, participant.jurisdiction, f'{obs.metric_name}={obs.metric_value}')
        flash('Survey/clinical observation recorded.', 'success')
        return redirect(url_for('participant_detail', subject_id=participant.id))

    log_audit(user.username, 'VIEW_RECORD', participant.id, participant.jurisdiction)
    observations = Observation.query.filter_by(participant_id=participant.id).order_by(Observation.recorded_date.asc()).all()

    chart_url = None
    if observations:
        fig, ax = plt.subplots(figsize=(7, 3.2))
        dates = [o.recorded_date.strftime('%Y-%m-%d') for o in observations]
        values = [o.metric_value for o in observations]
        ax.plot(dates, values, marker='o', linewidth=2, color='#0d6efd')
        ax.set_title(f'Longitudinal Trajectory: {participant.id}')
        ax.set_ylabel(observations[-1].metric_name)
        ax.grid(True, linestyle='--', alpha=0.5)
        plt.xticks(rotation=25)
        plt.tight_layout()

        img = io.BytesIO()
        plt.savefig(img, format='png')
        img.seek(0)
        chart_url = base64.b64encode(img.getvalue()).decode()
        plt.close(fig)

    return render_template(
        'participant_detail.html',
        participant=participant,
        observations=observations,
        chart_url=chart_url,
        region_endpoint=REGION_MAP[participant.jurisdiction]
    )


@app.route('/export/csv')
@login_required
def export_csv():
    user = User.query.get(session['user_id'])
    query = Participant.query
    if user.role != 'ADMIN':
        query = query.filter_by(jurisdiction=user.jurisdiction)

    participants = query.all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Subject_ID', 'Jurisdiction', 'AWS_Region', 'Site', 'Cohort', 'Sex', 'DOB', 'Status', 'Latest_Metric'])

    for p in participants:
        writer.writerow([
            p.id, p.jurisdiction, REGION_MAP[p.jurisdiction],
            p.site_name, p.cohort, p.sex, p.dob, p.status, p.get_latest_score()
        ])

    log_audit(user.username, 'EXPORT_CSV', 'DATASET_EXPORT', user.jurisdiction, f'Exported {len(participants)} records')

    mem = io.BytesIO()
    mem.write(output.getvalue().encode('utf-8'))
    mem.seek(0)
    return send_file(mem, mimetype='text/csv', as_attachment=True, download_name='registry_export.csv')


@app.route('/audit-logs')
@admin_required
def audit_logs():
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(200).all()
    return render_template('audit_logs.html', logs=logs)


def seed_initial_data():
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username=os.getenv('ADMIN_USERNAME', 'admin'),
            email='admin@trueffect-demo.ca',
            password=generate_password_hash(os.getenv('ADMIN_PASSWORD', 'AdminPass2027!')),
            role='ADMIN',
            jurisdiction='CA'
        )
        researcher_au = User(
            username='researcher_au',
            email='au-team@trueffect-demo.ca',
            password=generate_password_hash('Research2027!'),
            role='RESEARCHER',
            jurisdiction='AU'
        )
        db.session.add_all([admin, researcher_au])

    if Participant.query.count() == 0:
        from datetime import date
        samples = [
            Participant(id='SUBJ-CA-001', jurisdiction='CA', site_name='Health Sciences North (Sudbury)', cohort='Cohort A - Outcomes', dob=date(1984, 5, 12), sex='Female', status='ACTIVE', notes='Baseline intake completed'),
            Participant(id='SUBJ-AU-014', jurisdiction='AU', site_name='Royal Melbourne Study Centre', cohort='Cohort B - Registry', dob=date(1979, 11, 3), sex='Male', status='ACTIVE', notes='Routed to Sydney AWS region'),
            Participant(id='SUBJ-CH-007', jurisdiction='CH', site_name='University Hospital Zurich', cohort='Cohort A - Outcomes', dob=date(1991, 2, 24), sex='Female', status='COMPLETED', notes='Routed to Zurich AWS region')
        ]
        db.session.add_all(samples)
        db.session.flush()
        db.session.add_all([
            Observation(participant_id='SUBJ-CA-001', metric_name='QoL Survey Index', metric_value=62.5, recorded_date=date(2026, 10, 1)),
            Observation(participant_id='SUBJ-CA-001', metric_name='QoL Survey Index', metric_value=74.0, recorded_date=date(2026, 11, 15)),
            Observation(participant_id='SUBJ-AU-014', metric_name='QoL Survey Index', metric_value=58.0, recorded_date=date(2026, 11, 2))
        ])
        log_audit('system', 'SEED_DEMO_DATA', 'ALL', 'MULTI', 'Initialized sample CA/AU/CH cohorts')

    db.session.commit()


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        seed_initial_data()
    app.run(debug=os.getenv('FLASK_DEBUG', 'False').lower() == 'true')
