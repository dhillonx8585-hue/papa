const express = require("express");

const app = express();
const PORT = process.env.PORT || 3000;

app.get("/", (req, res) => {
  res.send("PAPAPLAYER is online!");
});

app.get("/status", (req, res) => {
  res.json({
    bot: "PAPAPLAYER",
    status: "Online"
  });
});

app.listen(PORT, () => {
  console.log(`PAPAPLAYER running on port ${PORT}`);
});
