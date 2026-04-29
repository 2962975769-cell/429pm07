import click
from flask.cli import with_appcontext
from flask import Flask
import getpass
import re
import sys
from typing import Optional
import logging

from app import db, create_app
from app.models import User, ServiceType, Elderly, Volunteer
from config import Config, get_config
from app.utils.database import DatabaseContext

logger = logging.getLogger(__name__)


def validate_password(password: str) -> tuple[bool, str]:
    if len(password) < 8:
        return False, "密码长度至少为8个字符"
    
    if not re.search(r'[A-Z]', password):
        return False, "密码必须包含至少一个大写字母"
    
    if not re.search(r'[a-z]', password):
        return False, "密码必须包含至少一个小写字母"
    
    if not re.search(r'[0-9]', password):
        return False, "密码必须包含至少一个数字"
    
    return True, "密码符合要求"


def validate_phone(phone: str) -> tuple[bool, str]:
    if not re.match(r'^1[3-9]\d{9}$', phone):
        return False, "请输入有效的11位手机号"
    return True, "手机号格式正确"


def validate_email(email: str) -> tuple[bool, str]:
    if not email:
        return True, ""
    if not re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', email):
        return False, "请输入有效的邮箱地址"
    return True, "邮箱格式正确"


@click.group()
def cli():
    pass


@cli.command('init-db')
@with_appcontext
def init_db_command():
    click.echo('初始化数据库...')
    
    try:
        db.create_all()
        click.echo(click.style('✓ 数据库初始化成功', fg='green'))
    except Exception as e:
        click.echo(click.style(f'✗ 数据库初始化失败: {str(e)}', fg='red'))
        sys.exit(1)


@cli.command('seed-services')
@with_appcontext
def seed_services_command():
    click.echo('初始化基础服务数据...')
    
    try:
        for service in Config.PUBLIC_SERVICE_TYPES:
            existing = ServiceType.query.filter_by(
                service_code=service['id']
            ).first()
            if not existing:
                new_service = ServiceType(
                    service_code=service['id'],
                    name=service['name'],
                    description=service['description'],
                    service_category='public',
                    price=0.0,
                    is_active=True
                )
                db.session.add(new_service)
                click.echo(f"  公益服务: {service['name']}")
        
        for service in Config.VALUE_ADDED_SERVICE_TYPES:
            existing = ServiceType.query.filter_by(
                service_code=service['id']
            ).first()
            if not existing:
                new_service = ServiceType(
                    service_code=service['id'],
                    name=service['name'],
                    description=service['description'],
                    service_category='value_added',
                    price=service['price'],
                    is_active=True
                )
                db.session.add(new_service)
                click.echo(f"  普惠服务: {service['name']} (¥{service['price']})")
        
        db.session.commit()
        click.echo(click.style('✓ 基础服务数据初始化成功', fg='green'))
        
    except Exception as e:
        db.session.rollback()
        click.echo(click.style(f'✗ 服务数据初始化失败: {str(e)}', fg='red'))
        sys.exit(1)


@cli.command('create-admin')
@click.option('--username', prompt=True, help='管理员用户名')
@click.option('--phone', prompt=True, help='管理员手机号')
@click.option('--email', prompt='邮箱（可选）', default='', help='管理员邮箱')
@click.option('--full-name', prompt='姓名', default='系统管理员', help='管理员姓名')
@with_appcontext
def create_admin_command(username, phone, email, full_name):
    click.echo('\n创建管理员账户...')
    
    while True:
        password = getpass.getpass('请输入密码: ')
        valid, message = validate_password(password)
        if valid:
            break
        click.echo(click.style(f'✗ {message}', fg='red'))
    
    while True:
        password_confirm = getpass.getpass('请确认密码: ')
        if password == password_confirm:
            break
        click.echo(click.style('✗ 两次密码输入不一致，请重试', fg='red'))
    
    valid, message = validate_phone(phone)
    if not valid:
        click.echo(click.style(f'✗ {message}', fg='red'))
        sys.exit(1)
    
    if email:
        valid, message = validate_email(email)
        if not valid:
            click.echo(click.style(f'✗ {message}', fg='red'))
            sys.exit(1)
    
    try:
        if User.query.filter_by(username=username).first():
            click.echo(click.style(f'✗ 用户名 "{username}" 已存在', fg='red'))
            sys.exit(1)
        
        if User.query.filter_by(phone=phone).first():
            click.echo(click.style(f'✗ 手机号 "{phone}" 已被注册', fg='red'))
            sys.exit(1)
        
        if email and User.query.filter_by(email=email).first():
            click.echo(click.style(f'✗ 邮箱 "{email}" 已被使用', fg='red'))
            sys.exit(1)
        
        admin = User(
            username=username,
            phone=phone,
            email=email if email else None,
            role='admin',
            full_name=full_name
        )
        admin.set_password(password)
        
        db.session.add(admin)
        db.session.commit()
        
        click.echo('\n' + click.style('✓ 管理员账户创建成功！', fg='green', bold=True))
        click.echo(f'  用户名: {username}')
        click.echo(f'  手机号: {phone}')
        if email:
            click.echo(f'  邮箱: {email}')
        click.echo(f'  姓名: {full_name}')
        
    except Exception as e:
        db.session.rollback()
        click.echo(click.style(f'✗ 创建管理员账户失败: {str(e)}', fg='red'))
        sys.exit(1)


@cli.command('setup')
@with_appcontext
def setup_command():
    click.echo(click.style('\n==============================================', fg='cyan', bold=True))
    click.echo(click.style('    邻里互助空巢老人志愿服务平台', fg='cyan', bold=True))
    click.echo(click.style('    初始化设置向导', fg='cyan', bold=True))
    click.echo(click.style('==============================================\n', fg='cyan', bold=True))
    
    admin_exists = User.query.filter_by(role='admin').first() is not None
    
    if admin_exists:
        click.echo(click.style('✓ 检测到已有管理员账户', fg='green'))
    else:
        click.echo(click.style('⚠ 未检测到管理员账户，请创建一个', fg='yellow'))
        click.echo('')
        
        username = click.prompt('请输入管理员用户名', type=str)
        phone = click.prompt('请输入管理员手机号', type=str)
        email = click.prompt('请输入管理员邮箱（可选）', type=str, default='')
        full_name = click.prompt('请输入管理员姓名', type=str, default='系统管理员')
        
        while True:
            password = getpass.getpass('请输入密码: ')
            valid, message = validate_password(password)
            if valid:
                break
            click.echo(click.style(f'✗ {message}', fg='red'))
        
        while True:
            password_confirm = getpass.getpass('请确认密码: ')
            if password == password_confirm:
                break
            click.echo(click.style('✗ 两次密码输入不一致，请重试', fg='red'))
        
        try:
            admin = User(
                username=username,
                phone=phone,
                email=email if email else None,
                role='admin',
                full_name=full_name
            )
            admin.set_password(password)
            
            db.session.add(admin)
            db.session.commit()
            
            click.echo(click.style('✓ 管理员账户创建成功！', fg='green'))
            
        except Exception as e:
            db.session.rollback()
            click.echo(click.style(f'✗ 创建管理员账户失败: {str(e)}', fg='red'))
            sys.exit(1)
    
    click.echo('\n' + click.style('初始化基础服务数据...', fg='cyan'))
    
    try:
        for service in Config.PUBLIC_SERVICE_TYPES:
            existing = ServiceType.query.filter_by(
                service_code=service['id']
            ).first()
            if not existing:
                new_service = ServiceType(
                    service_code=service['id'],
                    name=service['name'],
                    description=service['description'],
                    service_category='public',
                    price=0.0,
                    is_active=True
                )
                db.session.add(new_service)
                click.echo(f"  公益服务: {service['name']}")
        
        for service in Config.VALUE_ADDED_SERVICE_TYPES:
            existing = ServiceType.query.filter_by(
                service_code=service['id']
            ).first()
            if not existing:
                new_service = ServiceType(
                    service_code=service['id'],
                    name=service['name'],
                    description=service['description'],
                    service_category='value_added',
                    price=service['price'],
                    is_active=True
                )
                db.session.add(new_service)
                click.echo(f"  普惠服务: {service['name']} (¥{service['price']})")
        
        db.session.commit()
        click.echo(click.style('✓ 基础服务数据初始化成功', fg='green'))
        
    except Exception as e:
        db.session.rollback()
        click.echo(click.style(f'✗ 服务数据初始化失败: {str(e)}', fg='red'))
    
    click.echo('\n' + click.style('==============================================', fg='cyan', bold=True))
    click.echo(click.style('    平台初始化完成！', fg='green', bold=True))
    click.echo(click.style('==============================================', fg='cyan', bold=True))
    click.echo('\n下一步：')
    click.echo('  1. 启动Redis服务（用于Celery任务队列）')
    click.echo('  2. 启动Celery Worker: celery -A app.celery_app worker --loglevel=info')
    click.echo('  3. 启动Web服务: python run.py')
    click.echo('\n')


@cli.command('check-admin')
@with_appcontext
def check_admin_command():
    admin = User.query.filter_by(role='admin').first()
    
    if admin:
        click.echo(click.style('✓ 检测到管理员账户', fg='green'))
        click.echo(f'  用户名: {admin.username}')
        click.echo(f'  手机号: {admin.phone}')
        if admin.email:
            click.echo(f'  邮箱: {admin.email}')
        click.echo(f'  姓名: {admin.full_name}')
        click.echo(f'  创建时间: {admin.created_at}')
    else:
        click.echo(click.style('⚠ 未检测到管理员账户', fg='yellow'))
        click.echo('请运行 "flask create-admin" 或 "flask setup" 创建管理员账户')


@cli.command('list-services')
@with_appcontext
def list_services_command():
    click.echo('\n' + click.style('公益服务（免费）', fg='green', bold=True))
    click.echo('-' * 60)
    
    public_services = ServiceType.query.filter_by(
        service_category='public',
        is_active=True
    ).all()
    
    if public_services:
        for service in public_services:
            click.echo(f'  [{service.service_code}] {service.name}')
            click.echo(f'      描述: {service.description}')
            click.echo('')
    else:
        click.echo('  暂无公益服务')
    
    click.echo('\n' + click.style('普惠服务（收费）', fg='cyan', bold=True))
    click.echo('-' * 60)
    
    value_added_services = ServiceType.query.filter_by(
        service_category='value_added',
        is_active=True
    ).all()
    
    if value_added_services:
        for service in value_added_services:
            click.echo(f'  [{service.service_code}] {service.name} - ¥{service.price}')
            click.echo(f'      描述: {service.description}')
            click.echo('')
    else:
        click.echo('  暂无普惠服务')


@cli.command('list-users')
@click.option('--role', type=click.Choice(['all', 'admin', 'elderly', 'volunteer', 'user']), default='all')
@with_appcontext
def list_users_command(role):
    query = User.query
    
    if role != 'all':
        query = query.filter_by(role=role)
    
    users = query.all()
    
    click.echo(f'\n共 {len(users)} 个用户\n')
    
    for user in users:
        role_color = {
            'admin': 'red',
            'elderly': 'green',
            'volunteer': 'cyan',
            'user': 'white'
        }.get(user.role, 'white')
        
        click.echo(f"ID: {user.id}")
        click.echo(f"  用户名: {user.username}")
        click.echo(f"  姓名: {user.full_name}")
        click.echo(f"  手机号: {user.phone}")
        click.echo(f"  角色: {click.style(user.role, fg=role_color)}")
        click.echo(f"  状态: {click.style('活跃' if user.is_active else '禁用', fg='green' if user.is_active else 'red')}")
        click.echo('')


@cli.command('reset-password')
@click.option('--username', prompt=True, help='用户名')
@with_appcontext
def reset_password_command(username):
    user = User.query.filter_by(username=username).first()
    
    if not user:
        click.echo(click.style(f'✗ 用户 "{username}" 不存在', fg='red'))
        sys.exit(1)
    
    click.echo(f'\n重置密码 - 用户: {user.full_name} ({user.username})\n')
    
    while True:
        password = getpass.getpass('请输入新密码: ')
        valid, message = validate_password(password)
        if valid:
            break
        click.echo(click.style(f'✗ {message}', fg='red'))
    
    while True:
        password_confirm = getpass.getpass('请确认新密码: ')
        if password == password_confirm:
            break
        click.echo(click.style('✗ 两次密码输入不一致，请重试', fg='red'))
    
    try:
        user.set_password(password)
        db.session.commit()
        click.echo(click.style('✓ 密码重置成功！', fg='green'))
    except Exception as e:
        db.session.rollback()
        click.echo(click.style(f'✗ 密码重置失败: {str(e)}', fg='red'))
        sys.exit(1)


def register_cli(app: Flask):
    app.cli.add_command(cli)
