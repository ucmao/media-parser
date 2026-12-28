from flask import Blueprint, make_response, redirect, render_template, session, url_for
from src.api.access import generate_frontend_token
from src.db import get_db, setting

bp = Blueprint('web', __name__)


@bp.route('/')
def index():
    """前台展示页面（Landing Page）"""
    if setting('homepage_enabled', '1') != '1':
        user_id = session.get('user_id')
        if user_id:
            user = get_db().execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
            if user:
                if user['role'] == 'admin':
                    return redirect(url_for('admin.overview'))
                return redirect(url_for('portal.overview'))
        return redirect(url_for('auth.login'))

    api_enabled = setting('global_api_enabled', '1') == '1'
    demo_enabled = setting('demo_enabled', '1') == '1'
    response = make_response(render_template(
        'landing.html',
        api_enabled=api_enabled,
        demo_enabled=demo_enabled,
        parser_enabled=api_enabled and demo_enabled,
        frontend_token=generate_frontend_token(),
    ))
    # 抖音 CDN 会拒绝带站外 Referer 的视频请求，video 标签上的策略在 Chrome 中不生效。
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response
