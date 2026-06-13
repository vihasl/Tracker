import os
import json
import asyncio
import discord
from discord.ext import commands, tasks
from googleapiclient.discovery import build
from dotenv import load_dotenv
import aiohttp

# Load environment variables
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
YOUTUBE_API_KEY = os.getenv('YOUTUBE_API_KEY')

# Bot Setup
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='d', intents=intents)

# Persistence
CONFIG_FILE = 'config.json'

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=4)

# YouTube API Helper
class YouTubeService:
    def __init__(self, api_key):
        self.youtube = build('youtube', 'v3', developerKey=api_key)

    async def get_channel_stats(self, channel_id):
        # Using run_in_executor because googleapiclient is synchronous
        loop = asyncio.get_event_loop()
        try:
            request = self.youtube.channels().list(
                part='snippet,statistics',
                id=channel_id
            )
            response = await loop.run_in_executor(None, request.execute)

            if not response['items']:
                return None

            item = response['items'][0]
            stats = item['statistics']
            snippet = item['snippet']

            return {
                'title': snippet['title'],
                'description': snippet['description'],
                'thumbnail': snippet['thumbnails']['high']['url'],
                'subscribers': stats.get('subscriberCount', '0'),
                'views': stats.get('viewCount', '0'),
                'videos': stats.get('videoCount', '0'),
                'customUrl': snippet.get('customUrl', '')
            }
        except Exception as e:
            print(f"Error fetching YouTube stats: {e}")
            return None

youtube_service = YouTubeService(YOUTUBE_API_KEY)

# UI Components
class SetupModal(discord.ui.Modal, title='Setup YouTube Tracker'):
    channel_id = discord.ui.TextInput(
        label='YouTube Channel ID',
        placeholder='e.g., UC_x5XG1OV2P6uYZ5FSM9P3g',
        required=True,
        min_length=10
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        
        stats = await youtube_service.get_channel_stats(self.channel_id.value)
        if not stats:
            await interaction.followup.send("❌ Could not find a YouTube channel with that ID. Please check and try again.", ephemeral=True)
            return

        config = load_config()
        guild_id = str(interaction.guild_id)
        
        # Create the initial embed
        embed = discord.Embed(
            title=f"📊 Live Stats: {stats['title']}",
            description=f"**{stats['title']}** is being tracked!",
            color=discord.Color.red()
        )
        embed.set_thumbnail(url=stats['thumbnail'])
        embed.add_field(name="👥 Subscribers", value=f"**{int(stats['subscribers']):,}**", inline=True)
        embed.add_field(name="🎬 Videos", value=f"**{int(stats['videos']):,}**", inline=True)
        embed.add_field(name="👁️ Total Views", value=f"**{int(stats['views']):,}**", inline=False)
        embed.set_footer(text="Sata Interactive • YouTube Live Stats")

        message = await interaction.channel.send(embed=embed)
        
        config[guild_id] = {
            'channel_id': self.channel_id.value,
            'message_id': message.id,
            'discord_channel_id': interaction.channel_id,
            'last_stats': stats
        }
        save_config(config)

        await interaction.followup.send(f"✅ Successfully set up tracking for **{stats['title']}**!", ephemeral=True)

class SetupView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Setup Live Tracker", style=discord.ButtonStyle.primary, custom_id="setup_btn")
    async def setup_callback(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(SetupModal())

# Tasks
@tasks.loop(minutes=5)
async def update_stats():
    config = load_config()
    for guild_id, data in config.items():
        try:
            stats = await youtube_service.get_channel_stats(data['channel_id'])
            if not stats:
                continue

            channel = bot.get_channel(data['discord_channel_id'])
            if not channel:
                try:
                    channel = await bot.fetch_channel(data['discord_channel_id'])
                except:
                    continue

            try:
                message = await channel.fetch_message(data['message_id'])
            except discord.NotFound:
                continue

            # Update embed
            embed = discord.Embed(
                title=f"✨ Live Statistics: {stats['title']}",
                url=f"https://youtube.com/{stats.get('customUrl', f'channel/{data['channel_id']}')}",
                color=0xFF0000 # YouTube Red
            )
            embed.set_thumbnail(url=stats['thumbnail'])
            
            sub_count = int(stats['subscribers'])
            view_count = int(stats['views'])
            video_count = int(stats['videos'])

            # Premium formatting using code blocks and emojis
            embed.add_field(
                name="📊 Channel Growth", 
                value=f"**Subscribers**\n` {sub_count:,} `\n\n**Total Views**\n` {view_count:,} `", 
                inline=True
            )
            embed.add_field(
                name="🎥 Content", 
                value=f"**Total Videos**\n` {video_count:,} `", 
                inline=True
            )
            
            
            embed.set_footer(text=f"Live Tracking • Sata Interactive", icon_url="https://www.gstatic.com/youtube/img/branding/favicon/favicon_144x144.png")
            embed.timestamp = discord.utils.utcnow()

            await message.edit(embed=embed)
            
            # Update cache
            data['last_stats'] = stats
            save_config(config)
            
        except Exception as e:
            print(f"Error in update loop for guild {guild_id}: {e}")

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name} ({bot.user.id})')
    update_stats.start()
    print("Background tasks started.")

@bot.command()
@commands.has_permissions(administrator=True)
async def setup(ctx):
    """Sends the setup panel message."""
    embed = discord.Embed(
        title="📺 YouTube Live Stats Setup",
        description="Click the button below to configure the live subscriber and stats counter for this channel.",
        color=discord.Color.blurple()
    )
    embed.add_field(name="Step 1", value="Click 'Setup Live Tracker'", inline=False)
    embed.add_field(name="Step 2", value="Enter the YouTube Channel ID", inline=False)
    embed.set_footer(text="Admin only command")
    
    await ctx.send(embed=embed, view=SetupView())

if __name__ == '__main__':
    if not DISCORD_TOKEN or not YOUTUBE_API_KEY:
        print("Error: DISCORD_TOKEN or YOUTUBE_API_KEY not found in .env file.")
    else:
        bot.run(DISCORD_TOKEN)
