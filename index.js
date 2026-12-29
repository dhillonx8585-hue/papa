
const express = require("express");
const { IgApiClient } = require("instagram-private-api");

const app = express();
const ig = new IgApiClient();
const PORT = process.env.PORT || 3000;

let status = "Disconnected";

app.get("/", (req, res) => {
  res.send(`PAPAPLAYER: ${status}`);
});

app.get("/status", (req, res) => {
  res.json({ bot: "PAPAPLAYER", status });
});

app.listen(PORT, () => {
  console.log(`PAPAPLAYER running on port ${PORT}`);
});

async function startBot() {
  const username = process.env.IG_USERNAME;
  const password = process.env.IG_PASSWORD;
  const groupName = process.env.IG_GROUP_NAME;

  if (!username || !password || !groupName) {
    console.log("Missing Instagram environment variables");
    return;
  }

  try {
    status = "Connecting";

    ig.state.generateDevice(username);

    const account = await ig.account.login(
      username,
      password
    );

    console.log("Instagram login successful");

    const inbox = await ig.feed.directInbox().items();

    const groups = inbox.filter(
      t => t.is_group && t.thread_title === groupName.trim()
    );

    if (groups.length !== 1) {
      status = "Group not found or ambiguous";
      console.log("Check your group name and recent inbox");
      return;
    }

    const groupId = groups[0].thread_id;
    const thread = ig.entity.directThread(groupId);

    let lastTimestamp = Date.now() * 1000;
    status = "Connected";

    console.log("Instagram group connected");

    async function checkMessages() {
      try {
        const inbox = await ig.feed.directInbox().items();

        const group = inbox.find(
          t => t.thread_id === groupId
        );

        if (group) {
          const messages = [...(group.items || [])]
            .sort((a, b) => Number(a.timestamp) - Number(b.timestamp));

          for (const msg of messages) {
            const time = Number(msg.timestamp);

            if (!Number.isFinite(time) || time <= lastTimestamp) continue;

            lastTimestamp = time;

            if (String(msg.user_id) === String(account.pk)) continue;
            if (msg.item_type !== "text") continue;

            const command = msg.text.trim().toLowerCase();

            if (command === "!ping") {
              await thread.broadcastText("Pong! PAPAPLAYER is online.");
            }

            if (command === "!help") {
              await thread.broadcastText(
                "PAPAPLAYER Commands\n!ping - Check status\n!help - Command list"
              );
            }
          }
        }

        setTimeout(checkMessages, 60000);

      } catch (error) {
        status = "Stopped";
        console.log("Instagram connection stopped:", error.name);
      }
    }

    checkMessages();

  } catch (error) {
    status = "Login failed";
    console.log("Instagram login failed:", error.name);
  }
}

startBot();
