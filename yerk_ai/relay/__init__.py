"""The shared Yerk bot's relay: the program the project runs so that a person can add one Yerk bot to their server instead of
making a bot of their own. It hands each person's messages to their own Yerk and to no one else, in memory, and keeps nothing.

What it holds on disk: the bot's token, in a file its operator gives it, and one table, `servers.json`, of which server belongs
to which install: a server's id, a hash of the install's key, a hash of the id of the person who paired it, who may pair three,
and two dates (table.py); a row goes when its server is unpaired or its install has not connected for 90 days. What it holds in
memory: each install's connection and the channels it asked to hear, pairing codes for ten minutes, the tokens of interactions it
handed out for fifteen, how many calls and bytes each server's install sent and how many of its calls Discord refused, what its
channels did while it is being given its server, and which channel is in which server. What it passes: Discord's own events, to
the install of the server they happened in (wire.py), and that install's own calls, each checked against that server before the
bot's token goes on it (rest.py), with its query and its body written anew by the relay (body.py). A call waits in it for its
turn toward Discord, which the servers that ask take one after another (limits.py). What it keeps of a message: nothing. No body,
name or id reaches a file or a log line, and no key of an install's reaches Discord, nor the bot's token an install.

Toward an install it speaks Discord's own gateway and REST protocol, so the Discord library an install runs needs only another
address. It imports the standard library, aiohttp and itself: none of the rest of Yerk AI, and no Discord library, which would
keep message objects of its own.

Which test holds which of these, in tests/test_relay.py, tests/test_relay_limits.py and tests/test_relay_line.py:
- to their own Yerk and no one else's, the events: test_a_message_reaches_its_own_install_and_no_other_and_only_in_a_room_it_asked_for
  and test_an_interaction_goes_to_its_own_server_and_a_direct_message_and_the_relays_commands_to_no_install
- and the calls: test_a_call_on_its_own_server_goes_up_with_the_bots_token_and_one_on_anothers_never_goes,
  test_every_other_call_is_refused_by_the_relay, test_a_message_cannot_bring_in_one_of_another_server, test_a_nonce_is_its_installs_own
  and test_an_install_put_out_gets_nothing_by_a_call_it_held_open
- the body and the query written anew: test_nothing_an_install_wrote_goes_up_but_the_bytes_of_its_files,
  test_a_calls_query_is_written_anew_from_the_names_the_call_takes
- one server after another: test_the_next_turn_is_the_servers_that_had_its_last_one_longest_ago_and_no_second_has_more_than_forty,
  and what a call that waited is looked at for: test_a_call_is_read_and_looked_at_again_only_once_it_has_its_turn
- the token's file: test_the_token_is_read_from_a_file_no_one_else_can_read_and_is_said_nowhere
- the table and nothing beside it, no key to Discord: test_the_table_is_whole_private_and_never_two_rows_for_one and
  test_nothing_of_a_message_and_no_key_is_on_the_relays_disk_or_goes_to_discord; three servers a person:
  test_one_person_has_three_servers_at_most_whoevers_yerks_they_are; 90 days:
  test_an_install_not_seen_for_90_days_is_forgotten_and_one_that_is_connected_is_not
- the token to no install: test_an_answer_that_holds_the_bots_token_is_handed_to_no_one_and_a_redirect_is_not_followed
- ten minutes: test_a_code_typed_by_a_manager_pairs_that_server_and_the_waiting_computer_hears; fifteen, and no longer than the
  pairing: test_an_answer_goes_up_for_an_interaction_of_the_last_fifteen_minutes_and_of_this_pairing_alone
- what waits while an install connects: test_what_happens_to_a_servers_channels_while_an_install_connects_is_told_to_it; and
  nothing else does: test_a_person_whose_yerk_is_offline_is_told_so_once_and_a_message_there_goes_nowhere
- the log: test_no_line_of_the_log_holds_a_message_a_name_an_id_a_key_or_the_token and, for the text of a failure,
  test_a_failure_is_logged_by_its_kind_and_calls_with_no_key_the_relay_knows_by_their_count
- another address is all it needs: test_the_discord_library_yerk_uses_works_through_the_relay_unchanged
- the imports: test_the_relay_imports_the_standard_library_aiohttp_and_itself"""
