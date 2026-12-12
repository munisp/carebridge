import React, { useState, useRef } from "react";
import {
  Text,
  SafeAreaView,
  View,
  Pressable,
  Linking,
  Alert,
  StatusBar,
  Platform,
} from "react-native";
import { WebView } from "react-native-webview";
import Constants from "expo-constants";
import * as Speech from "expo-speech";
import * as Notify from "expo-notifications";
const { role, origin, issuer, phone } = Constants.expoConfig.extra;
const words = [
  ["English", "Care", "Visits", "Speak", "Daily reminder", "Call for help"],
  ["Yorùbá", "Ìtọ́jú", "Ìbẹ̀wò", "Sọ", "Ìrántí ojoojúmọ́", "Pe fún ìrànlọ́wọ́"],
  [
    "Igbo",
    "Nlekọta",
    "Nleta",
    "Kwuo",
    "Ncheta kwa ụbọchị",
    "Kpọọ maka enyemaka",
  ],
  [
    "Hausa",
    "Kulawa",
    "Ziyara",
    "Yi magana",
    "Tunatarwa kullum",
    "Nemi taimako",
  ],
  ["Pidgin", "Care", "Visit", "Talk", "Remind me daily", "Call for help"],
];
Notify.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});
async function remind(title) {
  if (Platform.OS === "android")
    await Notify.setNotificationChannelAsync("care", {
      name: "Care",
      importance: Notify.AndroidImportance.HIGH,
    });
  if (!(await Notify.requestPermissionsAsync()).granted)
    return Alert.alert("Allow notifications first");
  await Notify.cancelAllScheduledNotificationsAsync();
  await Notify.scheduleNotificationAsync({
    content: { title: "CareBridge", body: title },
    trigger: {
      type: Notify.SchedulableTriggerInputTypes.DAILY,
      hour: 9,
      minute: 0,
      channelId: "care",
    },
  });
  Alert.alert("09:00 • daily");
}
export default function App() {
  const [i, choose] = useState(0),
    [path, go] = useState(
      ["Family", "Companion"].includes(role) ? "/" : "/desk.html",
    ),
    [offline, fail] = useState(false);
  const w = words[i],
    web = useRef(null);
  const button = (name, fn, color = "#125b59") => (
    <Pressable
      accessibilityRole="button"
      onPress={fn}
      style={{
        padding: 10,
        margin: 2,
        borderRadius: 9,
        backgroundColor: color,
      }}
    >
      <Text style={{ color: "white", fontSize: 16 }}>{name}</Text>
    </Pressable>
  );
  const safe = (x) => /^https:\/\/[a-zA-Z0-9.-]+(:[0-9]+)?$/.test(x);
  const navigate = (x) => {
    fail(false);
    if (path === x) web.current?.reload();
    go(x);
  };
  return (
    <SafeAreaView
      style={{
        flex: 1,
        paddingTop: StatusBar.currentHeight,
        backgroundColor: "#112436",
      }}
    >
      <Text style={{ fontSize: 19, color: "white", padding: 8 }}>
        CareBridge · {role}
      </Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
        {button(w[1], () => navigate("/desk.html"))}
        {role !== "Living" && button(w[2], () => navigate("/"))}
        {role === "Companion" && (
          <>
            {button(w[0], () => choose((i + 1) % 5))}
            {button(w[3], () =>
              Speech.speak(w.slice(1).join(". "), {
                language: ["en", "yo", "ig", "ha", "en-NG"][i],
              }),
            )}
            {button(w[4], () =>
              Alert.alert("09:00", w[4], [
                {
                  text: "Stop",
                  onPress: () => Notify.cancelAllScheduledNotificationsAsync(),
                },
                {
                  text: "OK",
                  onPress: () =>
                    remind(w[1]).catch(() =>
                      Alert.alert("Reminder unavailable"),
                    ),
                },
              ]),
            )}
            {button(
              w[5],
              () =>
                /^\+[1-9]\d{6,14}$/.test(phone)
                  ? Linking.openURL("tel:" + phone)
                  : Alert.alert("Local support number unavailable"),
              "#992d23",
            )}
          </>
        )}
      </View>
      {!safe(origin) || !safe(issuer) ? (
        <Text style={{ color: "white" }}>
          Configure CARE_ORIGIN and LOGIN_ORIGIN (HTTPS).
        </Text>
      ) : offline ? (
        button("Offline · Retry", () => fail(false))
      ) : (
        <WebView
          ref={web}
          source={{ uri: origin + path }}
          incognito
          cacheEnabled={false}
          geolocationEnabled={role === "Caregiver"}
          allowsInlineMediaPlayback
          onError={() => fail(true)}
          onShouldStartLoadWithRequest={({ url }) =>
            [origin, issuer].some(
              (host) => url === host || url.startsWith(host + "/"),
            )
          }
        />
      )}
    </SafeAreaView>
  );
}
