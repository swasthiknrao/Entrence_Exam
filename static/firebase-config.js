import { initializeApp } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-app.js";
import { getAnalytics, isSupported } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-analytics.js";
import { getFirestore } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-firestore.js";

// Your web app's Firebase configuration
const firebaseConfig = {
  apiKey: "AIzaSyARwl1JYjk-rd2pgim-8FQnGu1PgBi3Y8Q",
  authDomain: "exam-fa9b0.firebaseapp.com",
  projectId: "exam-fa9b0",
  storageBucket: "exam-fa9b0.firebasestorage.app",
  messagingSenderId: "169047805650",
  appId: "1:169047805650:web:5a5382b711b8725af4270b",
  measurementId: "G-P3CD1TXYTB"
};

// Initialize Firebase
const app = initializeApp(firebaseConfig);
const db = getFirestore(app);
let analytics = null;

isSupported()
  .then((supported) => {
    if (supported) {
      analytics = getAnalytics(app);
      window.firebaseAnalytics = analytics;
    }
  })
  .catch((err) => {
    console.warn("Firebase Analytics unavailable:", err);
  });

window.firebaseApp = app;
window.firebaseDb = db;
window.firebaseConfig = firebaseConfig;

export { app, db, analytics, firebaseConfig };
