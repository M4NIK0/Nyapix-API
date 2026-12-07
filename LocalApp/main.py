import argparse

from src.utility.logger import setlogger
import src.cli.console
import logging
import src.cli.login_commands as login_commands
import src.cli.authors_commands as authors_commands
import src.cli.tags_commands as tags_commands
import src.cli.sources_commands as sources_commands
import src.cli.characters_commands as characters_commands
import src.cli.config_commands as config_commands
import src.cli.contents_commands as contents_commands
import src.cli.users_commands as users_commands
import src.cli.albums_commands as albums_commands
from src.utility.misc import SEARCH_FILTERS_HELP
from typing import List
import src.utility.config as config_utils

logger = logging.getLogger("main")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        prog="NyapixClient",
        description="A client for interacting with the Nyapix API.",
        epilog="For any questions or issues, please contact me on GitHub or open an issue.",
        formatter_class=argparse.RawTextHelpFormatter
    )

    parser.add_argument("-t", "--token", help="Nyapix API token")
    parser.add_argument("-l", "--log", help="Log level applied (0-5)", type=int, choices=range(0, 2), default=2)
    parser.add_argument("-u", "--url", help="API URL")
    parser.add_argument("-cmd", "--command", help="Command to execute and then arguments", nargs=argparse.REMAINDER)

    arguments = parser.parse_args()
    setlogger(arguments.log)

    console = src.cli.console.Console()
    console.create_command("config_reload", "Reload configuration", [], config_commands.command_reload_config, "Configuration")
    console.create_command("config_show", "Show configuration", [], config_commands.command_show_config,"Configuration")
    console.create_command("config_set_api_uri", "Set API URI", ["url"], config_commands.command_set_api_uri, "Configuration")

    console.create_command("check_token", "Check if token is valid", [], login_commands.command_check_token, "Login to Nyapix")
    console.create_command("login", "Login to Nyapix and save token (password is prompted if not given)", ["username", "password"], login_commands.command_login, "Login to Nyapix", secret_args_from=1)
    console.create_command("logout", "Logout from Nyapix and remove token", [], login_commands.command_logout, "Login to Nyapix")
    console.create_command("register", "Create an account if the API allows it (password is prompted)", ["username", "nickname"], login_commands.command_register, "Login to Nyapix")

    console.create_command("me_info", "Show your account information", [], users_commands.command_me_info, "Account")
    console.create_command("me_update", "Change your username, nickname or password (password is prompted)", ["username|nickname|password", "value"], users_commands.command_me_update, "Account")
    console.create_command("me_delete", "Delete your account and all your content", [], users_commands.command_me_delete, "Account")

    console.create_command("author_list", "List authors (page id starts at 1)", ["page"], authors_commands.command_list_authors, "Authors")
    console.create_command("author_search", "Search authors by name (page id starts at 1)", ["name", "page"], authors_commands.command_search_author, "Authors")
    console.create_command("author_id", "Get author id by name", ["name"], authors_commands.command_get_author_id, "Authors")
    console.create_command("author_name", "Get author name by id", ["id"], authors_commands.command_get_author_name, "Authors")
    console.create_command("author_create", "Create author by name", ["name"], authors_commands.command_create_author, "Authors")
    console.create_command("author_update", "Change an author's name", ["id", "name"], authors_commands.command_update_author, "Authors")
    console.create_command("author_delete", "Delete an author by id", ["id"], authors_commands.command_delete_author, "Authors")

    console.create_command("tag_list", "List tags (page id starts at 1)", ["page"], tags_commands.command_list_tags, "Tags")
    console.create_command("tag_search", "Search tags by name (page id starts at 1)", ["name", "page"], tags_commands.command_search_tag, "Tags")
    console.create_command("tag_id", "Get tag id by name", ["name"], tags_commands.command_get_tag_id, "Tags")
    console.create_command("tag_name", "Get tag name by id", ["id"], tags_commands.command_get_tag_name, "Tags")
    console.create_command("tag_create", "Create tag by name", ["name"], tags_commands.command_create_tag, "Tags")
    console.create_command("tag_update", "Change a tag's name", ["id", "name"], tags_commands.command_update_tag, "Tags")
    console.create_command("tag_delete", "Delete a tag by id", ["id"], tags_commands.command_delete_tag, "Tags")

    console.create_command("source_list", "List sources", [], sources_commands.command_list_sources, "Sources")
    console.create_command("source_id", "Get source id by name", ["name"], sources_commands.command_get_source_id, "Sources")
    console.create_command("source_name", "Get source name by id", ["id"], sources_commands.command_get_source_name, "Sources")
    console.create_command("source_create", "Create source by name", ["name"], sources_commands.command_create_source, "Sources")
    console.create_command("source_update", "Change a source's name", ["id", "name"], sources_commands.command_update_source, "Sources")
    console.create_command("source_delete", "Delete a source by id", ["id"], sources_commands.command_delete_source, "Sources")

    console.create_command("character_list", "List characters (page id starts at 1)", ["page"], characters_commands.command_list_characters, "Characters")
    console.create_command("character_search", "Search characters by name (page id starts at 1)", ["name", "page"], characters_commands.command_search_character, "Characters")
    console.create_command("character_id", "Get character id by name", ["name"], characters_commands.command_get_character_id, "Characters")
    console.create_command("character_name", "Get character name by id", ["id"], characters_commands.command_get_character_name, "Characters")
    console.create_command("character_create", "Create character by name", ["name"], characters_commands.command_create_character, "Characters")
    console.create_command("character_update", "Change a character's name", ["id", "name"], characters_commands.command_update_character, "Characters")
    console.create_command("character_delete", "Delete a character by id", ["id"], characters_commands.command_delete_character, "Characters")

    console.create_command("content_upload", "Upload content to database", ["file_path"], contents_commands.command_upload_content, "Contents")
    console.create_command("content_download", "Download content from database", ["content_id"], contents_commands.command_download_content, "Contents")
    console.create_command("content_thumbs", "Download content thumbnails", ["content_ids ..."], contents_commands.command_download_thumb, "Contents")
    console.create_command("content_info", "Get information about a content item", ["content_id"], contents_commands.command_content_info, "Contents")
    console.create_command("content_my", "Get a list of your uploaded content", ["page"], contents_commands.command_content_mine, "Contents")
    console.create_command("content_delete", "Delete a content item", ["content_id"], contents_commands.command_content_delete, "Contents")
    console.create_command("content_search", f"Search content (page id starts at 1), {SEARCH_FILTERS_HELP}", ["page", "filters ..."], contents_commands.command_content_search, "Contents")
    console.create_command("content_update", "Change one field of a content item: title, description, source, tags/characters/authors (ids separated by commas or 'none'), private (yes/no)", ["content_id", "field", "value"], contents_commands.command_content_update, "Contents")
    console.create_command("content_stream", "Get the chunked streaming URL of a video", ["content_id"], contents_commands.command_content_stream, "Contents")
    console.create_command("content_from_media", "Get the content id of a media id found in a content URL", ["video|image|audio", "media_id"], contents_commands.command_content_from_media, "Contents")

    console.create_command("album_create", "Create an album (description is prompted)", ["name"], albums_commands.command_create_album, "Albums")
    console.create_command("album_info", "Show an album and its contents", ["album_id"], albums_commands.command_album_info, "Albums")
    console.create_command("album_search", f"Search albums (page id starts at 1), {SEARCH_FILTERS_HELP}", ["page", "filters ..."], albums_commands.command_search_albums, "Albums")
    console.create_command("album_update", "Change an album's name or description", ["album_id", "name|description", "value"], albums_commands.command_update_album, "Albums")
    console.create_command("album_delete", "Delete an album (its contents are kept)", ["album_id"], albums_commands.command_delete_album, "Albums")
    console.create_command("album_add", "Add contents to an album", ["album_id", "content_ids ..."], albums_commands.command_album_add_content, "Albums")
    console.create_command("album_remove", "Remove contents from an album", ["album_id", "content_ids ..."], albums_commands.command_album_remove_content, "Albums")

    console.create_command("user_search", "Search users by username (page id starts at 1)", ["query", "page"], users_commands.command_user_search, "Administration")
    console.create_command("user_info", "Show a user's information", ["user_id"], users_commands.command_user_info, "Administration")
    console.create_command("user_update", "Change a user's username, nickname or password (password is prompted)", ["user_id", "username|nickname|password", "value"], users_commands.command_user_update, "Administration")
    console.create_command("user_set_type", "Change a user's account type", ["user_id", "admin|user|guest"], users_commands.command_user_set_type, "Administration")
    console.create_command("user_delete", "Delete a user and all their content", ["user_id"], users_commands.command_user_delete, "Administration")
    console.create_command("content_owner", "Show who uploaded a content item", ["content_id"], contents_commands.command_content_owner, "Administration")
    console.create_command("album_owner", "Show who owns an album", ["album_id"], albums_commands.command_album_owner, "Administration")

    if not arguments.command:
        console.run()
    else:
        print(arguments.command)
        console.run_command(arguments.command)

else:
    logger.error("This file should not be imported as a module.")
    exit(1)
