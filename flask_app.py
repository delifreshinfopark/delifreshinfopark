import sys
import os

# Add your app's directory to the Python path
project_home = '/home/delifreshinfopark/mysite'
if project_home not in sys.path:
    sys.path.insert(0, project_home)

# Import the Flask app
from app import app as application
