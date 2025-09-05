import firebase_admin
from firebase_admin import credentials, firestore
import argparse
from datetime import datetime

def setup_config():
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='Configure exam result visibility')
    parser.add_argument('--show-results', dest='show_results', action='store_true',
                      help='Enable showing results to students')
    parser.add_argument('--hide-results', dest='show_results', action='store_false',
                      help='Disable showing results to students')
    parser.set_defaults(show_results=None)
    args = parser.parse_args()

    try:
        # Initialize Firebase
        try:
            cred = credentials.Certificate('src/serviceAccountKey.json')
            firebase_admin.initialize_app(cred)
        except FileNotFoundError:
            try:
                cred = credentials.Certificate('serviceAccountKey.json')
                firebase_admin.initialize_app(cred)
            except FileNotFoundError:
                print("Error: serviceAccountKey.json not found in either the current directory or src/ directory")
                print("Please place your Firebase service account key file in one of these locations")
                return
        
        db = firestore.client()
        
        # Get the config document from Firebase
        config_ref = db.collection('config').document('exam_settings')
        config = config_ref.get()
        
        # If no command line argument was provided, just display current setting
        if args.show_results is None:
            if config.exists:
                config_data = config.to_dict()
                show_results = config_data.get('show_results', False)
                print(f"Current setting: {'SHOWING' if show_results else 'HIDING'} results to students")
                print("Use --show-results or --hide-results to change this setting")
            else:
                print("No configuration found. Default setting is to HIDE results.")
                print("Use --show-results to enable showing results to students")
            return
        
        # Update the configuration
        config_data = {
            'show_results': args.show_results,
            'last_updated': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        
        config_ref.set(config_data, merge=True)
        
        print(f"Configuration updated successfully!")
        print(f"Results are now {'SHOWING' if args.show_results else 'HIDDEN'} to students")
        
    except Exception as e:
        print(f"Error: {str(e)}")

if __name__ == "__main__":
    setup_config() 