import { _, interpolate } from './gettext';

/**
 * TapisTokenManager - Handles automatic logout when Tapis JWT tokens expire
 */
class TapisTokenManager {
    constructor() {
        this.checkInterval = null;
        this.warningShown = false;
        this.logoutTriggered = false;
        this.init();
    }

    init() {
        // Check if user has Tapis token info available
        if (window.tapisTokenInfo && window.tapisTokenInfo.expires_at) {
            this.startTokenMonitoring();
        }
    }

    startTokenMonitoring() {
        // Check token every 30 seconds
        this.checkInterval = setInterval(() => {
            this.checkTokenExpiration();
        }, 30000);

        // Also check immediately
        this.checkTokenExpiration();
    }

    checkTokenExpiration() {
        if (!window.tapisTokenInfo || !window.tapisTokenInfo.expires_at) {
            return;
        }

        const expiresAt = new Date(window.tapisTokenInfo.expires_at);
        const now = new Date();
        const timeUntilExpiry = expiresAt - now;
        if (Number.isNaN(timeUntilExpiry)) {
            this.handleTokenExpiration();
            return;
        }

        const minutesUntilExpiry = Math.floor(timeUntilExpiry / 60000);

        // Show warning 10 minutes before expiration
        if (minutesUntilExpiry <= 10 && minutesUntilExpiry > 0 && !this.warningShown) {
            this.showExpirationWarning(minutesUntilExpiry);
            this.warningShown = true;
        }

        // Auto-logout when token expires
        if (timeUntilExpiry <= 0) {
            this.handleTokenExpiration();
        }
    }

    // Fork (AUTH-02): say what signing out does and does not do to runs on Lonestar6.
    warningText(minutes) {
        return interpolate(_("Your Tapis session will expire in %(minutes)s minute(s). You will be logged out when it expires. Runs already on Lonestar6 keep running after you sign out. Sign in again to restart or resume a run."), { minutes });
    }

    showExpirationWarning(minutes) {
        const message = this.warningText(minutes);
        
        // Create a prominent warning banner
        const warningBanner = $(`
            <div id="tapis-token-warning" class="alert alert-warning alert-dismissible" style="
                position: fixed; 
                top: 0; 
                left: 0; 
                right: 0; 
                z-index: 9999; 
                margin: 0; 
                border-radius: 0;
                text-align: center;
            ">
                <button type="button" class="close" data-dismiss="alert">
                    <span>&times;</span>
                </button>
                <strong>Tapis Session Expiring!</strong> ${message}
                <button class="btn btn-sm btn-primary ml-2" onclick="window.location.href='/logout/';">
                    Log Out Now
                </button>
            </div>
        `);

        $('body').prepend(warningBanner);

        // Also show browser notification if supported
        if ('Notification' in window && Notification.permission === 'granted') {
            new Notification('Tapis Session Expiring', {
                body: message,
                icon: '/static/app/img/favicon.ico'
            });
        }
    }

    handleTokenExpiration() {
        if (this.logoutTriggered) {
            return;
        }

        this.logoutTriggered = true;

        // Clear the monitoring interval
        if (this.checkInterval) {
            clearInterval(this.checkInterval);
            this.checkInterval = null;
        }

        $('#tapis-token-warning').remove();
        this.redirectToLogout();
    }

    redirectToLogout() {
        window.location.href = '/logout/';
    }

    // Method to update token info after a new login or explicit state change
    updateTokenInfo(tokenInfo) {
        window.tapisTokenInfo = tokenInfo;
        this.warningShown = false;
        this.logoutTriggered = false;
        
        if (!this.checkInterval) {
            this.startTokenMonitoring();
        }
    }

    // Method to stop monitoring (when user logs out manually)
    stopMonitoring() {
        if (this.checkInterval) {
            clearInterval(this.checkInterval);
            this.checkInterval = null;
        }
        $('#tapis-token-warning').remove();
    }
}

// Initialize the token manager
$(document).ready(() => {
    window.tapisTokenManager = new TapisTokenManager();
});

export default TapisTokenManager;
