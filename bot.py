    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("my_requests", my_requests_command))
    app.add_handler(CommandHandler("search_requests", search_requests_command))
    app.add_handler(CommandHandler("draft", draft_command))

    app.add_handler(CommandHandler("setadmin", setadmin))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("pending", pending_command))
    app.add_handler(CommandHandler("search_user", search_user_command))
    app.add_handler(CommandHandler("userinfo", userinfo_command))
    app.add_handler(CommandHandler("logs", logs_command))

    app.add_handler(CommandHandler("ownerstats", ownerstats))
    app.add_handler(CommandHandler("maintenance", maintenance_command))
    app.add_handler(CommandHandler("setchannel", setchannel_command))
    app.add_handler(CommandHandler("backup", backup_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))

    app.add_handler(CallbackQueryHandler(user_callback, pattern=r"^(u:|cat:|detail:|edit:|delete:|draft:|rating:|a:|ad:)"))
    app.add_handler(CallbackQueryHandler(owner_callback, pattern=r"^owner:"))

    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & ~filters.COMMAND,
        user_message
    ))
    app.add_handler(MessageHandler(
        filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND,
        admin_text_input
    ))

    app.add_error_handler(error_handler)

    log.info("%s запущен", BOT_NAME)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
