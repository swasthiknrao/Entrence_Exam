const isTouchDevice = (
    (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) ||
    /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent)
);

// Function to enter fullscreen (desktop only without gesture errors)
function enterFullscreen() {
    if (isTouchDevice || !document.fullscreenEnabled) return;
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
        // Ignore gesture restrictions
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

// Enter fullscreen immediately when script loads
enterFullscreen();

// Also enter fullscreen when page loads
window.addEventListener('load', function() {
    enterFullscreen();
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