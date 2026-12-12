const role = process.env.APP_ROLE || "Family";
if (!["Family", "Companion", "Caregiver", "Clinical", "Living"].includes(role))
  throw Error("Unknown profile");
const bundle = "africa.carebridge." + role.toLowerCase();
module.exports = {
  expo: {
    name: "CareBridge " + role,
    slug: "carebridge-" + role.toLowerCase(),
    version: "0.5.0",
    plugins: ["expo-notifications"],
    ios: {
      bundleIdentifier: bundle,
      infoPlist: {
        NSLocationWhenInUseUsageDescription:
          "Confirm a care visit while on duty.",
        NSCameraUsageDescription: "Join an approved video call.",
        NSMicrophoneUsageDescription: "Speak in a care call.",
      },
    },
    android: {
      package: bundle,
      permissions: [
        "CAMERA",
        "RECORD_AUDIO",
        "ACCESS_FINE_LOCATION",
        "ACCESS_COARSE_LOCATION",
      ],
    },
    extra: {
      role,
      origin: process.env.CARE_ORIGIN,
      issuer: process.env.LOGIN_ORIGIN,
      phone: process.env.LOCAL_SUPPORT,
    },
  },
};
