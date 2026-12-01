const isMobileDevice = (
    (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) ||
    /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent)
);

// Function to enter fullscreen (safe for mobile browsers that require user gesture)
function enterFullscreen() {
    if (isMobileDevice || !document.fullscreenEnabled) return;
    const element = document.documentElement;
    try {
        let req = null;
        if (element.requestFullscreen) {
            req = element.requestFullscreen();
        } else if (element.webkitRequestFullscreen) {
            req = element.webkitRequestFullscreen();
        } else if (element.msRequestFullscreen) {
            req = element.msRequestFullscreen();
        }
        if (req && typeof req.catch === 'function') {
            req.catch(() => {});
        }
    } catch (err) {
        // Ignore browser gesture restrictions
    }
}

// Function to exit fullscreen
function exitFullscreen() {
    if (document.exitFullscreen) {
        document.exitFullscreen();
    } else if (document.webkitExitFullscreen) {
        document.webkitExitFullscreen();
    } else if (document.msExitFullscreen) {
        document.msExitFullscreen();
    }
}

// Force fullscreen immediately
enterFullscreen();

// Force fullscreen when DOM is ready
document.addEventListener('DOMContentLoaded', function() {
    enterFullscreen();
});

// Force fullscreen when page loads
window.addEventListener('load', function() {
    enterFullscreen();
});

// Force fullscreen when page becomes visible
document.addEventListener('visibilitychange', function() {
    if (document.visibilityState === 'visible') {
        enterFullscreen();
    }
});

// Handle fullscreen change events
document.addEventListener('fullscreenchange', function() {
    if (!document.fullscreenElement) {
        enterFullscreen();
    }
});

document.addEventListener('webkitfullscreenchange', function() {
    if (!document.webkitFullscreenElement) {
        enterFullscreen();
    }
});

document.addEventListener('msfullscreenchange', function() {
    if (!document.msFullscreenElement) {
        enterFullscreen();
    }
});

// Additional event listeners to ensure fullscreen persists
window.addEventListener('focus', function() {
    if (!document.fullscreenElement && !document.webkitFullscreenElement && !document.msFullscreenElement) {
        enterFullscreen();
    }
});

// Prevent exiting fullscreen with Escape key
document.addEventListener('keydown', function(event) {
    if (event.key === 'Escape') {
        event.preventDefault();
        enterFullscreen();
    }
});

// Force fullscreen periodically to ensure it stays in fullscreen mode
setInterval(function() {
    if (!document.fullscreenElement && !document.webkitFullscreenElement && !document.msFullscreenElement) {
        enterFullscreen();
    }
}, 1000); 