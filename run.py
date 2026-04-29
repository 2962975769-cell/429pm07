import os
from app import create_app, db
from app.models import (
    User, Elderly, Volunteer, Grid, VolunteerGroup,
    ServiceType, ServiceOrder, SmartDevice, DeviceData,
    Alert, AlertRecipient
)

app = create_app()


@app.shell_context_processor
def make_shell_context():
    return {
        'db': db,
        'User': User,
        'Elderly': Elderly,
        'Volunteer': Volunteer,
        'Grid': Grid,
        'VolunteerGroup': VolunteerGroup,
        'ServiceType': ServiceType,
        'ServiceOrder': ServiceOrder,
        'SmartDevice': SmartDevice,
        'DeviceData': DeviceData,
        'Alert': Alert,
        'AlertRecipient': AlertRecipient
    }


if __name__ == '__main__':
    is_production = os.getenv('FLASK_ENV') == 'production'
    debug_mode = not is_production
    
    host = os.getenv('HOST', '0.0.0.0')
    port = int(os.getenv('PORT', 5000))
    
    app.run(
        debug=debug_mode,
        host=host,
        port=port,
        use_reloader=not is_production,
        threaded=True
    )
